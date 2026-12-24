// Isolated container: /old:ro, /new:rw, /work:rw. Original SSD files stay untouched.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
const config = JSON.parse(fs.readFileSync('/work/store-identity.json', 'utf8'));
const excluded = new Set(['thumbs', 'encoded-video', 'profile', 'backups']);
const markerName = '.family-photos-store.json', markerPath = '/new/' + markerName;
const chunk = Buffer.alloc(1024 * 1024);
let remoteDirectoryFlushNeeded = false;
const flushDirectory = directory => {
  const fd = fs.openSync(directory, 'r');
  try { fs.fsyncSync(fd); }
  catch (error) {
    if (!['EINVAL', 'ENOTSUP', 'EOPNOTSUPP'].includes(error.code)) throw error;
    remoteDirectoryFlushNeeded = true;
  } finally { fs.closeSync(fd); }
};
const hashFile = file => {
  const hash = crypto.createHash('sha256'), fd = fs.openSync(file, 'r');
  try { let count; while ((count = fs.readSync(fd, chunk, 0, chunk.length, null))) hash.update(chunk.subarray(0, count)); }
  finally { fs.closeSync(fd); }
  return hash.digest('hex');
};
const save = (file, object) => {
  const temp = file + '.tmp', fd = fs.openSync(temp, 'w', 0o600);
  try { fs.writeSync(fd, JSON.stringify(object, null, 2) + '\n'); fs.fsyncSync(fd); } finally { fs.closeSync(fd); }
  fs.renameSync(temp, file);
  if (file.startsWith('/work/')) fs.chownSync(file, config.host_uid, config.host_gid);
  flushDirectory(path.dirname(file));
};
const statfs = () => { const s = fs.statfsSync('/new'); return {total_bytes: s.blocks * s.bsize, free_bytes: s.bavail * s.bsize}; };
if (process.argv[2] === 'space') { console.log(JSON.stringify(statfs())); process.exit(0); }
if (fs.existsSync(markerPath)) {
  const m = JSON.parse(fs.readFileSync(markerPath));
  if (m.store_id !== config.store_id || m.operation_id !== config.operation_id) throw new Error('Destination store identity mismatch');
} else {
  if (fs.readdirSync('/new').length) throw new Error('Unrecognized nonempty destination');
  save(markerPath, {store_id: config.store_id, operation_id: config.operation_id});
}
for (const name of [...excluded, 'upload', 'library']) {
  const p = '/old/' + name;
  if (!fs.lstatSync(p).isDirectory() || fs.lstatSync(p).isSymbolicLink()) throw new Error('Unexpected source directory type');
  fs.accessSync(p + '/.immich', fs.constants.R_OK);
}
for (const name of excluded) fs.mkdirSync('/new/' + name, {recursive: true});
const report = {verified: false, files: 0, bytes: 0, reused: 0, entries: [], started_at: new Date().toISOString()};
const visit = relative => {
  const src = path.join('/old', relative), dst = path.join('/new', relative), before = fs.lstatSync(src);
  if (before.isSymbolicLink() || (!before.isFile() && !before.isDirectory())) throw new Error('Unsupported source type');
  if (before.isDirectory()) {
    if (fs.existsSync(dst) && (!fs.lstatSync(dst).isDirectory() || fs.lstatSync(dst).isSymbolicLink())) throw new Error('Destination directory conflict');
    fs.mkdirSync(dst, {recursive: true});
    for (const child of fs.readdirSync(src).sort()) {
      if (!relative && excluded.has(child)) continue;
      if (!relative && child === markerName) throw new Error('Reserved marker exists in source');
      visit(path.join(relative, child));
    }
    flushDirectory(dst);
    return;
  }
  let digest;
  if (fs.existsSync(dst)) {
    if (!fs.lstatSync(dst).isFile() || fs.lstatSync(dst).isSymbolicLink() || fs.statSync(dst).size !== before.size) throw new Error('Existing destination file conflicts');
    digest = hashFile(src);
    if (hashFile(dst) !== digest) throw new Error('Existing destination bytes conflict');
    report.reused++;
  } else {
    const temp = dst + '.family-photos-copy-' + crypto.randomUUID();
    const input = fs.openSync(src, 'r'), output = fs.openSync(temp, 'wx', 0o600), hash = crypto.createHash('sha256');
    try {
      let count;
      while ((count = fs.readSync(input, chunk, 0, chunk.length, null))) {
        const part = chunk.subarray(0, count); hash.update(part);
        let offset = 0; while (offset < count) offset += fs.writeSync(output, part, offset, count - offset, null);
      }
      fs.fsyncSync(output);
    } catch (error) { try { fs.unlinkSync(temp); } catch {} throw error; }
    finally { fs.closeSync(input); fs.closeSync(output); }
    digest = hash.digest('hex');
    if (hashFile(temp) !== digest) throw new Error('Copied bytes failed verification');
    fs.utimesSync(temp, before.atime, before.mtime);
    fs.renameSync(temp, dst);
    flushDirectory(path.dirname(dst));
  }
  const after = fs.statSync(src);
  if (after.size !== before.size || after.mtimeMs !== before.mtimeMs) throw new Error('Source changed during quiesced copy');
  report.files++; report.bytes += before.size;
  report.entries.push({relative, size: before.size, sha256: digest});
};
visit('');
report.verified = true; report.finished_at = new Date().toISOString(); Object.assign(report, statfs());
report.remote_directory_flush_needed = remoteDirectoryFlushNeeded;
save('/work/migration.json', report);
console.log(JSON.stringify({verified: report.verified, files: report.files, bytes: report.bytes, reused: report.reused, total_bytes: report.total_bytes, free_bytes: report.free_bytes}));
