#!/usr/bin/env python3
"""Check the PRD, its frozen prototype baseline, and bidirectional page mapping.

Run from any directory with Python 3.9+:
    python3 design/validate_prd_traceability.py

For a partial documentation checkout, --tree-index accepts a GitHub recursive
tree response captured at the recorded baseline. Missing source files can then
be checked against that immutable tree; the result explicitly states this mode.
No project files are modified by this command.
"""
import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit


def git_blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument('--tree-index', type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    tree_index = {}
    tree_identity = None
    if args.tree_index:
        snapshot = json.loads(args.tree_index.read_text(encoding='utf-8'))
        tree_index = {x['path']: x for x in snapshot['tree']}
        tree_identity = snapshot.get('sha')
    errors = []
    baseline = json.loads((root/'design/prd-prototype-baseline.json').read_text(encoding='utf-8'))
    text = (root/'design/PRD.md').read_text(encoding='utf-8')
    catalog = json.loads((root/'design/ui/p0-html/catalog.json').read_text(encoding='utf-8'))
    with (root/'design/prd-prototype-map.csv').open(encoding='utf-8-sig', newline='') as file:
        mappings = list(csv.DictReader(file))
    pages = {x['screen_id']: x for x in catalog}
    rows = {x['screen_id']: x for x in mappings}
    expected_frs = {f'FR{i:02}' for i in range(1,40)}
    if len(pages) != len(catalog): errors.append('catalog contains duplicate page IDs')
    if len(rows) != len(mappings): errors.append('mapping contains duplicate page IDs')
    if set(rows) != set(pages):
        errors.append('mapping/catalog page difference: '+str(sorted(set(rows)^set(pages))))
    if len(pages) != baseline['page_count']:
        errors.append('page count differs from the recorded baseline')
    if len({p['module'] for p in catalog}) != baseline['module_count']:
        errors.append('module count differs from the recorded baseline')
    headings = list(re.finditer(r'^### 8\.(\d+) (FR\d{2}) .+$', text, re.M))
    if {m.group(2) for m in headings} != expected_frs or len(headings) != 39:
        errors.append('FR01-FR39 detail headings must each occur exactly once')
    sections = {}
    for match in headings:
        n, fr = int(match.group(1)), match.group(2)
        end = re.search(r'^### 8\.\d+ ', text[match.end():], re.M)
        section = text[match.start():match.end()+end.start() if end else len(text)]
        sections[fr] = section
        if n != int(fr[2:]): errors.append(f'{fr}: section number mismatch')
        if f'#### 8.{n}.1 页面元素与规则' not in section:
            errors.append(f'{fr}: missing page element subsection')
        if f'#### 8.{n}.2 BDD 用户故事与验收标准' not in section:
            errors.append(f'{fr}: missing BDD subsection')
        if not re.search(r'BDD-'+fr+r'-UI\d*', section):
            errors.append(f'{fr}: missing prototype UI BDD')
        for dimension in ['功能与场景','触发与前置','输入与输出','状态与完成','职责与交接','验收与证据','业务逻辑','交互细节','异常处理']:
            if f'| {dimension} |' not in section:
                errors.append(f'{fr}: missing dimension {dimension}')
    primary_owners=set()
    association_count=0
    for pid,page in pages.items():
        row=rows.get(pid)
        if not row:continue
        refs=set(page['requirement_refs'].split(';'))
        owner=row['primary_fr']
        related={x for x in row['supporting_frs'].split(';') if x}
        primary_owners.add(owner)
        if owner not in refs or related != refs-{owner}:
            errors.append(f'{pid}: primary/supporting FRs do not match catalog references')
        if row['parent'] != page['parent'] or row['module'] != page['module'] or row['page_name'] != page['name']:
            errors.append(f'{pid}: identity metadata mismatch')
        if row['route'] != 'ui/p0-html/index.html#'+pid:
            errors.append(f'{pid}: invalid prototype route')
        if row['prd_section'] != '8.'+str(int(owner[2:]))+'.1':
            errors.append(f'{pid}: invalid primary PRD subsection')
        if row['baseline_commit'] != baseline['commit']:
            errors.append(f'{pid}: baseline mismatch')
        if not row['visible_elements'].strip() or not row['source_files'].strip():
            errors.append(f'{pid}: missing visible elements or sources')
        for fr in refs:
            section=sections.get(fr,'')
            elements=section.split('页面元素与规则',1)[-1].split('BDD 用户故事与验收标准',1)[0]
            if not re.search(r'ui/p0-html/index\.html#'+re.escape(pid)+r'(?:\)|\s)', elements):
                errors.append(f'{pid}: missing link in {fr} page element subsection')
            association_count+=1
    if primary_owners != expected_frs:
        errors.append('every FR must have at least one primary page')
    route_refs=set(re.findall(r'ui/p0-html/index\.html#([A-Z]\d{2})', text))
    if route_refs-set(pages):errors.append('unknown PRD page routes: '+str(sorted(route_refs-set(pages))))
    if set(pages)-route_refs:errors.append('unlinked catalog pages: '+str(sorted(set(pages)-route_refs)))
    anchors=re.findall(r'<a id="([^"]+)"\s*></a>',text)
    if len(anchors)!=len(set(anchors)):errors.append('duplicate explicit Markdown anchors')
    for fr in expected_frs:
        if 'fr'+fr[2:] not in anchors:errors.append(f'{fr}: missing stable anchor')
    for ref in re.findall(r'\]\(#([^)]*)\)',text):
        if ref.startswith('fr') and ref not in anchors:errors.append('unknown FR anchor: '+ref)
    if '/Users/' in text:errors.append('PRD still contains machine-specific /Users/ links')
    if '正式原型尚未提供' in text:errors.append('obsolete missing-prototype statement remains')
    # Check all local file targets in the PRD and the companion alignment record.
    checked_links=set()
    for document in [root/'design/PRD.md',root/'design/PRD-原型对齐记录.md']:
        body=document.read_text(encoding='utf-8')
        for raw in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)',body):
            target=raw.strip().strip('<>')
            if target.startswith(('#','http://','https://','mailto:','data:')):continue
            target=unquote(urlsplit(target).path)
            if not target:continue
            candidate=(document.parent/target).resolve()
            try:rel=candidate.relative_to(root).as_posix()
            except ValueError:
                errors.append('local link escapes repository: '+target);continue
            if not candidate.is_file() and rel not in tree_index:
                errors.append('missing repository link: '+rel)
            checked_links.add(rel)
    local_sources=0
    indexed_sources=0
    if args.tree_index and tree_identity not in {baseline['commit'],baseline['git_tree']}:
        errors.append('tree index does not identify the recorded commit/tree')
    for rel,expected in baseline['source_blobs'].items():
        file=root/rel
        if file.is_file():
            actual=git_blob_sha(file.read_bytes());local_sources+=1
        elif rel in tree_index:
            actual=tree_index[rel]['sha'];indexed_sources+=1
        else:
            errors.append('missing baseline source: '+rel);continue
        if actual!=expected:errors.append('frozen source changed: '+rel)
    # A full Git checkout additionally verifies the whole UI and architecture trees.
    git_tree_checks={}
    try:
        inside=subprocess.run(['git','-C',str(root),'rev-parse','--is-inside-work-tree'],capture_output=True,text=True,check=True).stdout.strip()=='true'
    except (subprocess.CalledProcessError,FileNotFoundError):inside=False
    if inside:
        for rel,expected in baseline['protected_trees'].items():
            result=subprocess.run(['git','-C',str(root),'rev-parse','HEAD:'+rel],capture_output=True,text=True)
            git_tree_checks[rel]=result.stdout.strip() if result.returncode==0 else 'unavailable'
            if result.returncode or result.stdout.strip()!=expected:
                errors.append('committed protected tree differs from baseline: '+rel)
        changed=subprocess.run(['git','-C',str(root),'status','--porcelain','--','design/ui','design/assets/architecture'],capture_output=True,text=True)
        if changed.returncode or changed.stdout.strip():errors.append('protected source tree has working copy changes')
    ui_bdds=set(re.findall(r'\*\*(BDD-FR\d{2}-UI\d*)\b',text))
    production_bdds=set(re.findall(r'\*\*(BDD-FR\d{2}-[A-Z])(?!\w)',text))
    if len(production_bdds)!=baseline['production_bdd_count']:
        errors.append('original production BDD count changed')
    report={
        'status':'PASS' if not errors else 'FAIL',
        'baseline_commit':baseline['commit'],
        'validation_scope':'Document structure, pinned source hashes, local links and bidirectional traceability; not browser or production acceptance',
        'pages':len(pages),'modules':len({p['module'] for p in catalog}),
        'functional_requirements':len(sections),'primary_owners':len(primary_owners),
        'page_fr_associations':association_count,'linked_pages':len(route_refs),
        'production_bdds':len(production_bdds),'prototype_ui_bdds':len(ui_bdds),
        'local_file_links':len(checked_links),'local_source_hashes':local_sources,
        'pinned_tree_source_hashes':indexed_sources,'protected_git_trees':git_tree_checks,
        'mermaid_blocks':len(re.findall(r'^```mermaid\s*$',text,re.M)),
        'errors':errors,
    }
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 1 if errors else 0


if __name__=='__main__':
    sys.exit(main())
