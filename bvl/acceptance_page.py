"""Local, silent still comparison. The embedded JSON is data, never markup."""
import base64
import hashlib
import json
from pathlib import Path

from .storage import child


def write(root, data):
    template = Path(__file__).with_name('acceptance.html').read_text(encoding='utf8')
    script = template.split('<script>')[1].split('</script>')[0]
    token = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    for active in [None, *[f['id'] for f in data['films']]]:
        payload = json.dumps(dict(data,active=active), ensure_ascii=False,
                             allow_nan=False).replace('<',r'\u003c')
        page = template.replace('SCRIPT_HASH',token).replace('ACCEPTANCE_DATA',payload)
        with child(root,'index.html' if active is None else 'film-'+active+'.html').open('xb') as out:
            out.write(page.encode())
