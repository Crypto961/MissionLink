// Runs the real IDR Prep Studio back end (Code.gs + DemoData.gs) in Node with in-memory stand-ins for
// Sheets, Drive and the other Apps Script services, seeds the 12 synthetic demo disputes, and writes what
// the bot bridge returns (botHello, botQueue, botFillPlan, file bytes) to a JSON fixture.
//
//   node tools/prep_studio_sim.js [path/to/01-Web-App] [out.json]
//
// The cockpit's demo mode and tests serve this fixture through tests/mock_prep_studio.html.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const appDir = path.resolve(process.argv[2] || path.join(__dirname, '..', '..', 'oon-operating-model', 'IDR-Prep-Studio-v4-Build', '01-Web-App'));
const outFile = path.resolve(process.argv[3] || path.join(__dirname, '..', 'demo', 'prep_studio_demo.json'));

// ---------------------------------------------------------------- generic no-op chain for formatting calls
const noop = new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => '' : noop), apply: () => noop });

// ---------------------------------------------------------------- Sheets
class Range {
  constructor(sheet, r, c, nr, nc) { Object.assign(this, { sheet, r, c, nr, nc }); }
  getValues() {
    const out = [];
    for (let i = 0; i < this.nr; i++) {
      const row = this.sheet.data[this.r - 1 + i] || [];
      out.push(Array.from({ length: this.nc }, (_, j) => (row[this.c - 1 + j] === undefined ? '' : row[this.c - 1 + j])));
    }
    return out;
  }
  getDisplayValues() { return this.getValues().map(r => r.map(String)); }
  getValue() { return this.getValues()[0][0]; }
  setValues(v) {
    v.forEach((row, i) => {
      const target = this.sheet.data[this.r - 1 + i] || (this.sheet.data[this.r - 1 + i] = []);
      row.forEach((x, j) => { target[this.c - 1 + j] = x; });
    });
    return this;
  }
  setValue(x) { return this.setValues([[x]]); }
  getRow() { return this.r; }
  getNumRows() { return this.nr; }
  getLastRow() { return this.r + this.nr - 1; }
}
for (const m of ['setNumberFormat', 'setNumberFormats', 'setFontWeight', 'setBackground', 'setFontColor', 'setWrap', 'setDataValidation',
  'clearDataValidations', 'setNote', 'clearContent', 'setHorizontalAlignment', 'setVerticalAlignment', 'setFontSize', 'protect',
  'setBorder', 'clearFormat', 'setFontFamily', 'activate', 'setWrapStrategy', 'createFilter', 'getFilter', 'merge', 'setRichTextValue']) {
  Range.prototype[m] = function () { return this; };
}
Range.prototype.clearContent = function () {
  for (let i = 0; i < this.nr; i++) for (let j = 0; j < this.nc; j++) { const row = this.sheet.data[this.r - 1 + i]; if (row) row[this.c - 1 + j] = ''; }
  return this;
};

class Sheet {
  constructor(name) { this.name = name; this.data = []; }
  getName() { return this.name; }
  getLastRow() { let n = this.data.length; while (n && !(this.data[n - 1] || []).some(v => v !== '' && v != null)) n--; return n; }
  getLastColumn() { return this.data.reduce((m, r) => Math.max(m, (r || []).length), 0); }
  getMaxRows() { return Math.max(1000, this.data.length); }
  getMaxColumns() { return Math.max(26, this.getLastColumn()); }
  getDataRange() { return new Range(this, 1, 1, Math.max(1, this.getLastRow()), Math.max(1, this.getLastColumn())); }
  getRange(a, b, c, d) {
    if (typeof a === 'string') {
      const m = a.match(/^([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?$/);
      const col = s => s.split('').reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0);
      if (!m) return new Range(this, 1, 1, 1, 1);
      return new Range(this, +m[2], col(m[1]), m[4] ? +m[4] - +m[2] + 1 : 1, m[3] ? col(m[3]) - col(m[1]) + 1 : 1);
    }
    return new Range(this, a, b, c || 1, d || 1);
  }
  appendRow(row) { this.data[this.getLastRow()] = row.slice(); return this; }
  deleteRow(r) { this.data.splice(r - 1, 1); }
  deleteRows(r, n) { this.data.splice(r - 1, n); }
  insertRowsAfter() {} insertRowAfter() {} insertColumnsAfter() {} setFrozenRows() {} setColumnWidth() {} setColumnWidths() {}
  autoResizeColumns() {} hideColumns() {} showColumns() {} setTabColor() {} hideSheet() {} showSheet() {} getFilter() { return null; }
  getFrozenRows() { return 1; } protect() { return noop; } getProtections() { return []; } setConditionalFormatRules() {}
  getConditionalFormatRules() { return []; } clearConditionalFormatRules() {} isSheetHidden() { return false; } setName(n) { this.name = n; }
  activate() { return this; } getSheetId() { return 1; } getParent() { return SS; } clear() { this.data = []; return this; }
  getRangeList() { return noop; } setRowHeight() {} setRowHeights() {} createTextFinder() { return noop; } getIndex() { return 1; }
}
const SS = {
  sheets: {},
  getId: () => 'sheet-sim',
  getUrl: () => 'https://docs.google.com/spreadsheets/d/sheet-sim',
  getName: () => 'IDR Prep Studio (simulated)',
  getSheetByName(n) { return this.sheets[n] || null; },
  insertSheet(n) { return (this.sheets[n] = new Sheet(n)); },
  getSheets() { return Object.values(this.sheets); },
  deleteSheet(sh) { delete this.sheets[sh.name]; },
  setActiveSheet() {}, moveActiveSheet() {}, toast() {}, getSpreadsheetTimeZone: () => 'UTC'
};

// ---------------------------------------------------------------- Drive
let nextId = 1;
const files = {};
const folders = {};
const iter = list => { let i = 0; return { hasNext: () => i < list.length, next: () => list[i++] }; };
function makeBlob(bytes, type, name) {
  const b = { bytes: Array.from(bytes || []), type: type || 'application/octet-stream', name: name || 'file' };
  return { getBytes: () => b.bytes.slice(), getContentType: () => b.type, getName: () => b.name, setName(n) { b.name = n; return this; },
    getAs(t) { return makeBlob(b.bytes, t, b.name); }, getDataAsString: () => Buffer.from(b.bytes.map(x => x & 255)).toString('utf8'), copyBlob() { return makeBlob(b.bytes, b.type, b.name); } };
}
function makeFile(blob, parent) {
  const id = 'F' + String(nextId++).padStart(6, '0');
  const f = { id, blob, parent, trashed: false,
    getId: () => id, getName: () => blob.getName(), getUrl: () => 'https://drive.google.com/file/d/' + id + '/view',
    getSize: () => blob.getBytes().length, getBlob: () => blob, getMimeType: () => blob.getContentType(),
    moveTo(folder) { f.parent = folder; return f; }, setTrashed(t) { f.trashed = !!t; }, isTrashed: () => f.trashed,
    getDateCreated: () => new Date(), getParents: () => iter([f.parent]), setName(n) { blob.setName(n); return f; }, getDownloadUrl: () => '' };
  files[id] = f;
  return f;
}
function makeFolder(name, parent) {
  const id = 'D' + String(nextId++).padStart(6, '0');
  const kids = [];
  const fo = { id, name, trashed: false,
    getId: () => id, getName: () => name, getUrl: () => 'https://drive.google.com/drive/folders/' + id,
    createFolder(n) { const k = makeFolder(n, fo); kids.push(k); return k; },
    getFoldersByName: n => iter(kids.filter(k => k.getName() === n && !k.trashed)),
    getFolders: () => iter(kids.filter(k => !k.trashed)),
    getFiles: () => iter(Object.values(files).filter(x => x.parent === fo && !x.trashed)),
    getFilesByName: n => iter(Object.values(files).filter(x => x.parent === fo && !x.trashed && x.getName() === n)),
    createFile(a, content, type) { return makeFile(typeof a === 'string' ? makeBlob(Buffer.from(String(content || '')), type, a) : a, fo); }, setTrashed(t) { fo.trashed = !!t; }, isTrashed: () => fo.trashed,
    addEditor() { return fo; }, addViewer() { return fo; }, setSharing() { return fo; }, getParents: () => iter(parent ? [parent] : []) };
  folders[id] = fo;
  return fo;
}
const driveRoot = makeFolder('My Drive', null);
const DriveApp = {
  createFolder: n => driveRoot.createFolder(n),
  getFolderById: id => { if (!folders[id]) throw new Error('No folder ' + id); return folders[id]; },
  getFileById: id => { if (!files[id]) throw new Error('No file ' + id); return files[id]; },
  getRootFolder: () => driveRoot,
  getFoldersByName: n => driveRoot.getFoldersByName(n),
  Access: {}, Permission: {}
};

// ---------------------------------------------------------------- the rest
let activeUser = 'owner@demo.example';
const pad = n => String(n).padStart(2, '0');
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function formatDate(d, tz, f) {
  d = new Date(d);
  const h = d.getUTCHours();
  const tokens = { yyyy: d.getUTCFullYear(), MMM: MONTHS[d.getUTCMonth()], MM: pad(d.getUTCMonth() + 1), dd: pad(d.getUTCDate()),
    d: d.getUTCDate(), HH: pad(h), h: h % 12 || 12, mm: pad(d.getUTCMinutes()), ss: pad(d.getUTCSeconds()), a: h < 12 ? 'AM' : 'PM', z: 'UTC',
    EEE: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][d.getUTCDay()], u: d.getUTCDay() || 7 };
  return f.replace(/yyyy|MMM|MM|dd|HH|mm|ss|EEE|d|h|a|z|u/g, t => tokens[t]);
}
const caches = {};
const cache = { get: k => (k in caches ? caches[k] : null), put: (k, v) => { caches[k] = String(v); }, remove: k => { delete caches[k]; },
  removeAll: ks => ks.forEach(k => delete caches[k]), getAll: ks => Object.fromEntries(ks.filter(k => k in caches).map(k => [k, caches[k]])),
  putAll: o => Object.assign(caches, o) };
const props = {};
const propStore = { getProperty: k => (k in props ? props[k] : null), setProperty: (k, v) => { props[k] = String(v); return propStore; },
  deleteProperty: k => { delete props[k]; return propStore; }, getProperties: () => Object.assign({}, props), setProperties: o => { Object.assign(props, o); return propStore; } };
const fakePdf = Buffer.from('%PDF-1.4\n% simulated confirmation PDF\n%%EOF\n');

const sandbox = {
  console, Logger: { log: () => {} },
  SpreadsheetApp: { getActiveSpreadsheet: () => SS, openById: () => SS, flush: () => {}, getUi: () => noop,
    newDataValidation: () => noop, newConditionalFormatRule: () => noop, BorderStyle: {}, WrapStrategy: {}, DataValidationCriteria: {},
    ProtectionType: {} },
  DriveApp,
  Utilities: {
    formatDate, getUuid: () => require('crypto').randomUUID(), sleep: () => {},
    base64Encode: b => Buffer.from(Array.from(b).map(x => x & 255)).toString('base64'),
    base64Decode: s => Array.from(Buffer.from(String(s), 'base64')).map(x => (x > 127 ? x - 256 : x)),
    newBlob: (bytes, type, name) => makeBlob(typeof bytes === 'string' ? Array.from(Buffer.from(bytes)) : bytes, type, name),
    computeDigest: () => [], DigestAlgorithm: {}, Charset: {}
  },
  CacheService: { getScriptCache: () => cache, getUserCache: () => cache, getDocumentCache: () => cache },
  PropertiesService: { getScriptProperties: () => propStore, getUserProperties: () => propStore, getDocumentProperties: () => propStore },
  LockService: { getScriptLock: () => ({ waitLock() {}, tryLock: () => true, releaseLock() {}, hasLock: () => true }) },
  Session: { getActiveUser: () => ({ getEmail: () => activeUser }), getEffectiveUser: () => ({ getEmail: () => 'owner@demo.example' }),
    getScriptTimeZone: () => 'UTC', getTemporaryActiveUserKey: () => 'k' },
  HtmlService: { createTemplateFromFile: () => ({ evaluate: () => ({ getBlob: () => makeBlob(fakePdf, 'text/html', 'x.html'),
      setTitle() { return this; }, addMetaTag() { return this; }, setXFrameOptionsMode() { return this; }, getContent: () => '' }) }),
    createHtmlOutput: html => ({ getBlob: () => makeBlob(Buffer.concat([fakePdf, Buffer.from(String(html || '').replace(/<[^>]+>/g, ' '))]), 'text/html', 'output.html'),
      setTitle() { return this; }, addMetaTag() { return this; }, setXFrameOptionsMode() { return this; } }), XFrameOptionsMode: {} },
  MailApp: { sendEmail: () => {}, getRemainingDailyQuota: () => 100 },
  ScriptApp: { newTrigger: () => noop, getProjectTriggers: () => [], deleteTrigger: () => {}, getService: () => ({ getUrl: () => '' }) },
  MimeType: { PDF: 'application/pdf' }
};
vm.createContext(sandbox);
const load = f => vm.runInContext(fs.readFileSync(path.join(appDir, f), 'utf8'), sandbox, { filename: f });
load('Code.gs');
load('DemoData.gs');
// Top-level `let` state lives in the script scope; reset it between "server calls" as Apps Script would.
const resetCall = () => vm.runInContext(
  "TABLES_ = {}; SCHEMA_ = null; OPTIONS_ = null; OPTION_ROWS_ = null; ACTIVE_BY_ = null; STRICT_ = null; USERS_ = null;" +
  "LEARN_ = null; FIELD_TYPES_ = null; try { SETTINGS_ = null; } catch (e) {}", sandbox);
const call = (expr, user) => {
  if (user) activeUser = user;
  resetCall();
  Object.keys(caches).forEach(k => delete caches[k]);
  return vm.runInContext(expr, sandbox);
};

call('setup()', 'owner@demo.example');
call('seedDemoData()', 'owner@demo.example');
// A US desk member to call the bridge as (the bridge refuses LB Members).
call("saveUser_({ email: 'us.desk@demo.example', name: 'US Desk Demo', role: ROLES.us, team: 'US desk', active: true }, 'owner@demo.example')", 'owner@demo.example');
const US = 'us.desk@demo.example';
const hello = call('botHello()', US);
const queue = call('botQueue()', US);
const plans = {};
const fileData = {};
for (const item of queue) {
  const plan = call('botFillPlan(' + JSON.stringify(item.id) + ')', US);
  plans[item.id] = plan;
  const all = [].concat(...plan.pages.concat([plan.finalPage]).map(p => p.sections.map(s => s.fields)), ...plan.lines.map(l => l.fields))
    .flat().filter(f => f.type === 'file').flatMap(f => f.files);
  for (const file of all) {
    if (fileData[file.fileId]) continue;
    const chunk = call('botFileChunk(' + JSON.stringify(item.id) + ', ' + JSON.stringify(file.fileId) + ', 0)', US);
    if (!chunk.done) throw new Error('demo file larger than one chunk');
    fileData[file.fileId] = chunk.data;
  }
}
// Role checks hold: an LB Member is refused.
let lbRefused = false;
try { call('botQueue()', 'r.haddad@demo.example'); } catch (e) { lbRefused = /role|Access/i.test(e.message); }
if (!lbRefused) throw new Error('LB Member was not refused by botQueue');

fs.mkdirSync(path.dirname(outFile), { recursive: true });
const fixture = { generatedBy: 'tools/prep_studio_sim.js', generatedOn: hello.today, hello, queue, plans, fileData };
fs.writeFileSync(outFile, JSON.stringify(fixture, null, 1));
// The demo Prep Studio page loads the same data as a script (file:// pages cannot fetch JSON).
fs.writeFileSync(outFile.replace(/\.json$/, '.js'), '// Generated by tools/prep_studio_sim.js. Synthetic data only.\nwindow.PREP_STUDIO_DEMO = ' + JSON.stringify(fixture) + ';\n');
console.log('queue:', queue.map(q => q.id + ' ' + q.kind + ' lines=' + q.lines + ' band=' + q.band).join('\n       '));
console.log('wrote', outFile, Object.keys(plans).length, 'plans', Object.keys(fileData).length, 'files');
