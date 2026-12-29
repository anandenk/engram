function paintSky() {
  const scene = $('scene');
  const canvas = $('sky');
  const { clientWidth: width, clientHeight: height } = scene;
  const scale = Math.min(devicePixelRatio, 2);
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  function cloud(x,y,radius,flatten,angle,colors) {
    ctx.save();
    ctx.translate(x * width,y * height);
    ctx.rotate(angle);
    ctx.scale(1,flatten);
    const fog = ctx.createRadialGradient(0,0,0,0,0,radius);
    for (const [stop,color] of colors) fog.addColorStop(stop,color);
    ctx.fillStyle = fog;
    ctx.fillRect(-radius,-radius,radius*2,radius*2);
    ctx.restore();
  }
  cloud(.48,.58,width*.70,.42,-.31,[[0,'rgba(124,119,139,.36)'],[.42,'rgba(79,80,102,.19)'],[1,'rgba(0,0,0,0)']]);
  cloud(.72,.63,width*.55,.30,.43,[[0,'rgba(132,78,49,.18)'],[.42,'rgba(94,68,56,.10)'],[1,'rgba(0,0,0,0)']]);
  cloud(.26,.53,width*.57,.36,-.42,[[0,'rgba(94,112,154,.20)'],[.48,'rgba(66,71,95,.10)'],[1,'rgba(0,0,0,0)']]);
  let seed = 73926;
  function random() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  for (let index = 0; index < 2050; index++) {
    const x = random() * width;
    const spread = (random() + random() + random() - 1.5) * .42;
    const y = index < 1450 ? height*(.64 - .25*x/width + spread) : height*random();
    const luminosity = .025 + .32 * random() ** 2;
    ctx.fillStyle = 'rgba(192,200,223,' + luminosity + ')';
    const size = .30 + .92 * random() ** 3;
    ctx.fillRect(x,y,size,size);
  }
}
const { memories, related } = payload;
const records = new Map([...memories, ...related].map(record => [record.id, record]));
const active = memories.filter(note => !note.archived);
const archived = memories.filter(note => note.archived);
const adjacency = new Map([...records.keys()].map(id => [id, new Set()]));
for (const record of records.values()) {
  for (const target of record.links) {
    adjacency.get(record.id).add(target);
    adjacency.get(target).add(record.id);
  }
}
const nearing = active.filter(note => note.lowDays !== null).sort((a,b) =>
  b.lowDays - a.lowDays || a.strength - b.strength
);
const $ = id => document.getElementById(id);
const search = $('search');
const panel = $('panel');
const filters = [...document.querySelectorAll('.zone')];
const pointButtons = new Map();
const positions = new Map();
const prettyDate = new Intl.DateTimeFormat(undefined, {
  year:'numeric', month:'short', day:'numeric', timeZone:'UTC'
});
const briefDate = new Intl.DateTimeFormat(undefined, {
  month:'short', day:'numeric', timeZone:'UTC'
});
let selected = null;
let filter = null;
let query = '';
let archiveOpen = false;
let returnFocus = null;

function element(tag, classes, text) {
  const node = document.createElement(tag);
  if (classes) node.className = classes;
  if (text != null) node.textContent = text;
  return node;
}

function button(classes, text, action) {
  const node = element('button', classes, text);
  node.type = 'button';
  node.onclick = action;
  return node;
}

function formatDate(value, formatter) {
  return formatter.format(new Date(value + 'T00:00:00Z'));
}

function countMemories(count) {
  return count + (count === 1 ? ' memory' : ' memories');
}

function visible(note) {
  return (!filter || note.status === filter) &&
    (!query || (note.title + ' ' + note.body).toLowerCase().includes(query));
}

function daysToArchive(note) {
  return note.lowDays === null ? null : Math.max(0, snapshot.archiveDays - note.lowDays);
}

function archiveTiming(note) {
  const days = daysToArchive(note);
  if (days === null) return '';
  return days === 0 ? 'Eligible at next decay run' :
    'Eligible in ' + days + (days === 1 ? ' day' : ' days') + ' if strength stays low';
}

function layout() {
  const { clientWidth: width, clientHeight: height } = $('plot');
  const occupied = [];
  for (const note of active) {
    const x = width * (1 - note.strength);
    const exactY = height * (1 - note.importance);
    const y = [0, -12, 12, -24, 24].map(offset => exactY + offset).find(candidate =>
      candidate >= 0 && candidate <= height &&
      occupied.every(other => Math.hypot(other.x - x, other.y - candidate) > 14)
    ) ?? exactY;
    const point = pointButtons.get(note.id);
    point.style.left = x + 'px';
    point.style.top = y + 'px';
    point.firstChild.classList.toggle('left', x > width * .66);
    point.firstChild.classList.toggle('below', y < 20);
    const position = { x, y };
    positions.set(note.id, position);
    occupied.push(position);
  }
  paintSky();
  drawEdges();
}

function drawEdges() {
  const origin = positions.get(selected);
  const edges = [];
  if (origin) {
    for (const id of adjacency.get(selected)) {
      const target = positions.get(id);
      if (!target || pointButtons.get(id).disabled) continue;
      const dx = target.x - origin.x;
      const dy = target.y - origin.y;
      const edge = element('i', 'edge');
      edge.style.left = origin.x + 'px';
      edge.style.top = origin.y + 'px';
      edge.style.width = Math.hypot(dx, dy) + 'px';
      edge.style.transform = 'rotate(' + Math.atan2(dy, dx) + 'rad)';
      edges.push(edge);
    }
  }
  $('edges').replaceChildren(...edges);
}

function clearFilters() {
  filter = null;
  query = search.value = '';
}

function openRecord(id) {
  const record = records.get(id);
  if (!record) return;
  if (pointButtons.has(id) && !visible(record)) clearFilters();
  if (panel.hidden) returnFocus = document.activeElement;
  selected = id;
  archiveOpen = false;
  render();
  $('close').focus({ preventScroll: true });
}

function openArchive() {
  if (archiveOpen) {
    closePanel();
    return;
  }
  if (panel.hidden) returnFocus = $('archive');
  selected = null;
  archiveOpen = true;
  render();
  $('close').focus({ preventScroll: true });
}

function closePanel(restoreFocus = true) {
  selected = null;
  archiveOpen = false;
  render();
  if (restoreFocus) returnFocus?.focus({ preventScroll: true });
  returnFocus = null;
}

function label(record) {
  if (record.kind === 'state') return record.tracker;
  if (record.kind === 'themes') return 'Theme';
  return record.archived ? 'Archived memory' : record.pinned ? 'Pinned memory' : record.status + ' memory';
}

function memoryDetails(note) {
  const summary = element('p', 'note-body', note.body);
  const metrics = element('dl', 'metrics');
  for (const [key, value] of [
    ['Strength', note.strength.toFixed(2)],
    ['Importance', note.importance.toFixed(2)],
    ['Last active', formatDate(note.activity, briefDate)],
  ]) {
    const cell = element('div');
    cell.append(element('dt', '', key), element('dd', '', value));
    metrics.append(cell);
  }
  const children = [summary, metrics];
  if (note.lowDays !== null) {
    children.push(element('p', 'context archive-status', archiveTiming(note)));
    children.push(element('p', '', 'Archive timer started ' + note.lowDays +
      (note.lowDays === 1 ? ' day' : ' days') + ' before this snapshot.'));
  }
  return children;
}

function recordDetails(record) {
  const children = [element('div', 'crumb', label(record)), element('h2', '', record.title)];
  if (record.kind === 'memory') {
    children.push(...memoryDetails(record));
  } else {
    const fields = element('div', 'state-fields');
    fields.append(element('p', '', 'Status · ' + record.status));
    if (record.due) fields.append(element('p', '', 'Due ' + formatDate(record.due, prettyDate)));
    children.push(fields);
  }

  const neighbors = [...adjacency.get(record.id)];
  if (neighbors.length) {
    const group = element('div', 'related');
    for (const id of neighbors) {
      const other = records.get(id);
      const chip = button('pill', other.title, () => openRecord(id));
      chip.title = label(other);
      chip.setAttribute('aria-label', other.title + ', ' + label(other));
      group.append(chip);
    }
    children.push(element('h3', '', 'Linked records'), group);
  }
  return children;
}

function archiveList(title, notes, subtext) {
  const list = element('ul', 'record-list');
  for (const note of notes) {
    const control = button('', note.title, () => openRecord(note.id));
    control.append(element('small', '', subtext(note)));
    const row = element('li');
    row.append(control);
    list.append(row);
  }
  return [element('h3', '', title), list];
}

function archiveDetails() {
  const children = [element('h2', '', 'Archive')];
  if (nearing.length) children.push(...archiveList('Nearing archive', nearing, archiveTiming));
  if (archived.length) {
    children.push(...archiveList('Archived memories', archived, note => 'Strength ' + note.strength.toFixed(2)));
  } else {
    children.push(element('p', '', 'No archived memories in this snapshot.'));
  }
  return children;
}

function render() {
  const neighbors = adjacency.get(selected);
  let matches = 0;
  for (const note of active) {
    const match = visible(note);
    if (match) matches++;
    const point = pointButtons.get(note.id);
    point.classList.toggle('dimmed', !match);
    point.classList.toggle('linked', Boolean(neighbors?.has(note.id)));
    point.disabled = !match;
    point.setAttribute('aria-pressed', String(note.id === selected));
  }
  for (const control of filters) {
    control.setAttribute('aria-pressed', String(control.dataset.filter === filter));
  }
  $('status').hidden = matches > 0;
  $('status').value = active.length ? 'No memories match this view' : 'No active memories in this snapshot';
  $('map').setAttribute('aria-pressed', String(!archiveOpen));
  $('archive').setAttribute('aria-pressed', String(archiveOpen));
  panel.hidden = !selected && !archiveOpen;
  panel.setAttribute('aria-label', archiveOpen ? 'Archive' : 'Memory details');
  if (selected) $('panel-content').replaceChildren(...recordDetails(records.get(selected)));
  if (archiveOpen) $('panel-content').replaceChildren(...archiveDetails());
  drawEdges();
}

function configurePlot() {
  const { active: strong, cooling: middle } = snapshot.cutoffs;
  const centers = { active: (1 - strong) / 2, cooling: 1 - (strong + middle) / 2, fading: 1 - middle / 2 };
  const statusCounts = { active:0, cooling:0, fading:0 };
  for (const note of active) statusCounts[note.status]++;
  for (const control of filters) {
    const status = control.dataset.filter;
    control.style.left = (100 * centers[status]) + '%';
    control.querySelector('small').textContent = countMemories(statusCounts[status]);
    control.onclick = () => {
      filter = filter === status ? null : status;
      closePanel(false);
    };
  }
  for (const [name, value] of Object.entries(snapshot.cutoffs)) {
    const left = (100 * (1 - value)) + '%';
    document.querySelector('[data-cutoff="' + name + '"]').style.left = left;
    const tick = document.querySelector('[data-tick="' + name + '"]');
    tick.style.left = left;
    tick.textContent = value.toFixed(2).slice(1);
  }
  for (const note of active) {
    const classes = ['star', note.status];
    if (note.pinned) classes.push('pinned');
    if (daysToArchive(note) === 0) classes.push('eligible');
    const point = button(classes.join(' '), null, () => openRecord(note.id));
    point.setAttribute('aria-label', note.title + ', ' + label(note) + ', strength ' + note.strength.toFixed(2));
    point.append(element('span', 'star-name', note.title));
    pointButtons.set(note.id, point);
    $('points').append(point);
  }
}

$('summary').textContent = countMemories(active.length) + ' · ' + formatDate(snapshot.today, prettyDate);
if (nearing.length) {
  const next = nearing[0];
  const days = daysToArchive(next);
  const timing = days === 0 ? 'Eligible now' : days === 1 ? 'In 1 day' : 'In ' + days + ' days';
  $('queue').hidden = false;
  $('next-archive').append(element('span', 'urgent', timing), element('span', '', next.title));
  $('next-archive').onclick = () => openRecord(next.id);
}
search.oninput = () => {
  filter = null;
  query = search.value.trim().toLowerCase();
  closePanel(false);
};
search.onkeydown = event => {
  if (event.key === 'Enter' && query) openRecord(active.find(visible)?.id);
};
$('map').onclick = () => closePanel(false);
$('archive').onclick = openArchive;
$('close').onclick = () => closePanel();
$('names').onclick = () => {
  const show = $('scene').classList.toggle('names');
  $('names').setAttribute('aria-pressed', String(show));
  $('names').textContent = show ? 'Hide names' : 'Show names';
};
$('reset').onclick = () => {
  clearFilters();
  if ($('scene').classList.contains('names')) $('names').click();
  closePanel(false);
};
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !panel.hidden) closePanel();
});

configurePlot();
render();
layout();
new ResizeObserver(layout).observe($('scene'));
