#!/usr/bin/env python3
# Seed the documented Memories cache from exactly eight authorized originals.
import io, json, os, urllib.request
from pathlib import Path
from PIL import Image, ImageOps
from immich_memories.cache.thumbnail_cache import ThumbnailCache
ids=json.loads(Path('/run/seed-manifest.json').read_text())['ids']
assert len(ids)==8 and len(set(ids))==8
base=os.environ['IMMICH_URL'].rstrip('/')+'/api'
headers={'x-api-key':os.environ['IMMICH_API_KEY']}
root=Path('/home/immich/.immich-memories')
originals=root/'first-film-originals';originals.mkdir(mode=0o700,exist_ok=True)
cache=ThumbnailCache(root/'cache-first-film/thumbnails')
total=0
for asset_id in ids:
 path=originals/(asset_id+'.original')
 if path.exists():payload=path.read_bytes()
 else:
  req=urllib.request.Request(base+'/assets/'+asset_id+'/original',headers=headers)
  with urllib.request.urlopen(req,timeout=45) as response:
   if int(response.headers.get('Content-Length','0'))>25*1024*1024:raise RuntimeError('Original over 25 MiB')
   payload=response.read(25*1024*1024+1)
  if len(payload)>25*1024*1024:raise RuntimeError('Original over 25 MiB')
  with Image.open(io.BytesIO(payload)) as image:image.verify()
  path.write_bytes(payload);path.chmod(0o600)
 total+=len(payload)
 if total>100*1024*1024:raise RuntimeError('Batch over 100 MiB')
 with Image.open(io.BytesIO(payload)) as image:
  preview=ImageOps.exif_transpose(image).convert('RGB')
  preview.thumbnail((2048,2048),Image.Resampling.LANCZOS)
  data=io.BytesIO();preview.save(data,format='JPEG',quality=90)
  cache.put(asset_id,'preview',data.getvalue())
 print('Local preview',asset_id,'original_bytes='+str(len(payload)),flush=True)
print(json.dumps({'original_count':len(ids),'original_bytes':total,'cache':str(cache.cache_dir)}))
