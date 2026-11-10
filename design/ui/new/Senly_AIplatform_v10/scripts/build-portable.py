from pathlib import Path
import re,base64,mimetypes,json,hashlib
root=Path(__file__).resolve().parents[1];out=root/'dist'/'Senly_AIplatform_v10_2026-11-08.html';out.parent.mkdir(exist_ok=True)
html=(root/'index.html').read_text();scripts=re.findall(r'<script src="([^"]+)" defer></script>',html)
styles=re.findall(r'<link rel="stylesheet" href="([^"]+)">',html)
assets={p.relative_to(root).as_posix():'data:'+mimetypes.guess_type(p.name)[0]+';base64,'+base64.b64encode(p.read_bytes()).decode() for p in (root/'assets').rglob('*') if p.is_file() and p.suffix.lower() in ['.png','.svg']}
required=set()
def embed(text):
    for asset in sorted(assets,key=len,reverse=True):
        if asset in text:
            required.add(asset)
            text=text.replace(asset+'?v=senly',assets[asset]).replace(asset,assets[asset])
    return text
for name in styles:
 css=embed((root/name).read_text()).replace('</style','<\\/style')
 html=html.replace('<link rel="stylesheet" href="'+name+'">','<style data-source="'+name+'">\n'+css+'\n</style>')
html=re.sub(r'\s*<script src="[^"]+" defer></script>','',html)
html=embed(html)
assetmap={k:v for k,v in assets.items() if '/icons/' in k}
inline=['<script>\nconst SENLY_ASSETS='+json.dumps(assetmap,separators=(',',':'))+';\n</script>']
for name in scripts:
 src=(root/name).read_text();src=re.sub(r'\n?//# sourceMappingURL=.*','',src)
 src=embed(src) if not name.startswith('assets/vendor/') else src
 src=src.replace('</script','<\\/script').replace('</SCRIPT','<\\/SCRIPT')
 inline.append('<script data-source="'+name+'">\n'+src+'\n</script>')
html=html.replace('</body>','\n'.join(inline)+'\n</body>')
html=html.replace('<title>Senly · 工作台</title>','<title>Senly · AI 中台</title>')
out.write_text(html)
print(json.dumps({'output':str(out),'bytes':out.stat().st_size,'scripts':len(scripts),'styles':len(styles),'assets':len(required),'sha256':hashlib.sha256(out.read_bytes()).hexdigest()},ensure_ascii=False))
(root/'tests/portable-build.json').write_text(json.dumps({'scripts':scripts,'styles':styles,'required_assets':sorted(required),'all_assets_embedded':True,'source_commit':'98bc5b36ec0f28ba77d8e18a688f9571926b8810'},ensure_ascii=False,indent=2))
