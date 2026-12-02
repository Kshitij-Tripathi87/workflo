"""Resolve the official PostgreSQL fixture image without printing registry tokens."""
import datetime
import hashlib
import json
from pathlib import Path
import urllib.error
import urllib.request

HERE=Path(__file__).resolve().parent
(HERE/'results').mkdir(exist_ok=True)
with urllib.request.urlopen('https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/postgres:pull',timeout=30) as response:
    token=json.load(response)['token']
base='https://registry-1.docker.io/v2/library/postgres/'
headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json'}
def fetch(path):
    with urllib.request.urlopen(urllib.request.Request(base+path,headers=headers),timeout=30) as response:
        raw=response.read()
        return json.loads(raw),response.headers.get('Docker-Content-Digest') or 'sha256:'+hashlib.sha256(raw).hexdigest()
requested='16.16'
try: index,digest=fetch('manifests/'+requested)
except urllib.error.HTTPError as error:
    if error.code!=404: raise
    requested='16'
    index,digest=fetch('manifests/'+requested)
platform=next(item for item in index['manifests'] if item.get('platform',{}).get('os')=='linux' and item['platform'].get('architecture')=='amd64')
manifest,_=fetch('manifests/'+platform['digest'])
config,_=fetch('blobs/'+manifest['config']['digest'])
versions=[entry for entry in config['config']['Env'] if entry.startswith(('PG_MAJOR=','PG_VERSION='))]
record={'observed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':base+'manifests/'+requested,'tag':requested,'index_digest':digest,'linux_amd64_digest':platform['digest'],'versions':versions,'image':'postgres:'+requested+'@'+digest,'claim':'Official library registry identity over HTTPS; not release-signature verification'}
(HERE/'results/image.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record,indent=2))
