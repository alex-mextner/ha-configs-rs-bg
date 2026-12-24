// Runs before every Immich start after activation. No credentials are needed here.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
const config = JSON.parse(fs.readFileSync(process.argv[2] || '/opt/family-photos/store-identity.json', 'utf8'));
const root = '/data';
const decode = value => value.replace(/\\([0-7]{3})/g, (_, oct) => String.fromCharCode(parseInt(oct, 8)));
const mounts = fs.readFileSync('/proc/self/mountinfo', 'utf8').trim().split('\n').map(line => {
  const [before, after] = line.split(' - ');
  const a = before.split(' '), b = after.split(' ');
  return {target: decode(a[4]), options: a[5].split(','), type: b[0], source: decode(b[1])};
});
const fail = why => { throw new Error(`Photo storage startup guard: ${why}`); };
const main = mounts.find(m => m.target === root);
if (!main || main.type !== 'cifs' || main.source !== config.share || !main.options.includes('rw')) fail('expected writable CIFS store is absent');
const marker = JSON.parse(fs.readFileSync(path.join(root, '.family-photos-store.json'), 'utf8'));
if (marker.store_id !== config.store_id || marker.operation_id !== config.operation_id) fail('store identity mismatch');
const mainDevice = fs.statSync(root).dev;
for (const name of ['upload', 'library']) {
  if (fs.lstatSync(path.join(root, name)).isSymbolicLink() || fs.statSync(path.join(root, name)).dev !== mainDevice) fail('original directories do not share the media filesystem');
}
for (const name of ['thumbs', 'encoded-video', 'profile', 'backups']) {
  const target = path.join(root, name), mount = mounts.find(m => m.target === target);
  if (!mount || !['ext4', 'xfs', 'btrfs'].includes(mount.type) || !mount.options.includes('rw') || fs.statSync(target).dev === mainDevice) fail('derived directory is not a writable local filesystem mount');
}
for (const name of ['upload', 'library', 'thumbs', 'encoded-video', 'profile', 'backups']) fs.accessSync(path.join(root, name, '.immich'), fs.constants.R_OK);
const probe = path.join(root, `.family-photos-startup-${crypto.randomUUID()}`);
let fd;
try { fd = fs.openSync(probe, 'wx', 0o600); fs.writeSync(fd, 'storage-check\n'); fs.fsyncSync(fd); }
finally { if (fd !== undefined) { fs.closeSync(fd); fs.unlinkSync(probe); } }
console.log('Photo storage startup guard passed');
