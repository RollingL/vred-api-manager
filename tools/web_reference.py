"""Convert the annual Autodesk Help pages (Sphinx and Epydoc until 2026, a new layout since 2027) into the local index."""
import collections
import json
import re
from pathlib import Path

from .online import PAGES

# Raise this when the same web pages would produce different local files, so that snapshots are renewed.
CONVERTER = 3
# Headings of the official pages that Python would not find. The summary of the page and the other years have the right name.
TYPOS = {"vrdEnvironmentMaterial.setilluminatevolumes": "vrdEnvironmentMaterial.setIlluminateVolumes",
         "vrOSGWidget.setScreenSpaceAO": "vrOSGWidget.setScreenspaceAO",
         "vrMaterialService.getMaterialsWithAllTag": "vrMaterialService.getMaterialsWithAllTags",
         "vrdCameaNode.activate": "vrdCameraNode.activate", "vrdCameraNode.etAimConstraintSources": "vrdCameraNode.getAimConstraintSources",
         "vrCameraNode.setUpVectorConstraintSources": "vrdCameraNode.setUpVectorConstraintSources",
         "vrdGpuInfo1.getHasMemorySharingSupport": "vrdGPUInfo.getHasMemorySharingSupport", "vrdGpuInfo1.getName": "vrdGPUInfo.getName"}
# "Deprecated" often follows the description. A deprecated parameter does not make the function deprecated.
DEPRECATED = re.compile(r"(?:^|[.:]\s+)\(?Deprecated\b|\bThis (?:class|command|function|method|signal) is deprecated\b", re.I)
# Typing errors in the summaries until 2026. The same pages document these functions under their real names.
MISSPELLED = {"setUseExistingRelution", "etApplyMaterialsFromAssetManager", "ngetProjectionCenter"}
# The last release listed in the help of the years without release notes for the Python API.
LAST_RELEASE = {"2021": "2021.3", "2022": "2022.3", "2023": "2023.4"}


def flat(e):
    return ' '.join(''.join(e.itertext()).replace('¶','').split())
def code(e):
    # Line numbers are printed inside the code block and must not become part of the code.
    if e.get('class') in ('linenos','lineno'):return ''
    return (e.text or '')+''.join(code(child)+(child.tail or '') for child in e)
def pieces(e):
    if e.tag in ('script','style','img') or e.get('class') in ('related-links','headerlink'):
        return
    if e.tag=='pre':
        yield e,code(e).strip('\n')
        return
    if e.tag in ('h1','h2','h3','h4','h5','h6','th','dt','br') or not len(e):
        if flat(e):yield e,flat(e)
        return
    temp=[]
    if e.text:temp.append(e.text)
    for child in list(e):
        if child.tag in ('a','span','strong','code','em','b','i','u','small','sup','sub','kbd','tt','font'):
            temp.extend(child.itertext())
        else:
            value=' '.join(''.join(temp).split())
            if value:yield e,value
            temp=[]
            yield from pieces(child)
        if child.tail:temp.append(child.tail)
    value=' '.join(''.join(temp).split())
    if value:yield e,value



def convert(book, out):
    catalog = book.catalog
    examples = book.examples
    guides = book.guides
    sources = {}
    names = set()
    year = book.year
    version = book.release
    legacy = int(year) <= 2026
    before_2026 = int(year) < 2026
    notes_path = "docs/whatsnew/whatsnew" + version.replace(".", "") + ".rst.txt"
    fingerprints = book.fingerprints()

    def write(path, text):
        if (not re.fullmatch(r"[a-zA-Z0-9_./-]+", path) or ".." in path
                or path.casefold() in names or not (out/path).resolve().is_relative_to(out.resolve())):
            raise ValueError("官网页面本地路径无效或重复：" + path)
        names.add(path.casefold())
        p = out/path
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(text.encode("utf8"))

    def dump(path, obj):
        write(path, json.dumps(obj,ensure_ascii=False,indent=2)+"\n")

    def load(key, path):
        page = book.page(key)
        url = book.url + book.path(key)
        sources[path] = dict(url=url, title=flat(page.find(".//h1")), sha256_html=fingerprints[url])
        return page,url

    def render(key,path):
        el,url=load(key,path)
        lines=['Source: '+url,'']
        markers=[]
        for e,s in pieces(el):
            if not s:continue
            if e.tag=='pre':
                if before_2026 and markers and markers[-1][2].startswith('class '):
                    # Until 2025 the values of an enum are printed as one block, in 2021 as leftover Markdown.
                    text=[re.sub(r'^>\s*','',x).strip() for x in s.splitlines()]
                    text=[x for x in text if x]
                    marked=any(x.startswith('#### ') for x in text)
                    if marked or all(re.fullmatch(r'(?:class )?\w+(?:\(\))?',x) for x in text):
                        for x in text:
                            if not marked or x.startswith('#### '):
                                x=x.removeprefix('#### ')
                                markers.append((len(lines),e,x))
                            lines.append(x)
                        continue
                lines.extend(['',*s.splitlines(),''])
            else:
                if (e.tag == "p" and re.fullmatch(r"(?:class|attribute) [\w.]+(?:\(.*\))?", s)
                        or not legacy and e.tag=="li" and s.isidentifier() and e.find("./strong/code") is not None
                        or e.tag in ('h2','h3','h4','h5','h6') or e.tag=='dt' and 'sig-object' in e.get('class','') or s=='class vrMaterialTypes'):
                    if s.startswith("Returns the intersection of the given"): 
                        lines.append(s)
                        continue
                    markers.append((len(lines),e,s))
                lines.append(s)
        write(path,'\n'.join(lines)+'\n')
        return lines,markers

    rows=[]
    corrected=set()
    bases={}
    toc=[]
    def v2_file(key):
        return key.split('_API_V2_class_')[-1].removesuffix('.html').removesuffix('_html')
    v2_files={v2_file(key) for key in catalog if '_API_V2_class_' in key}
    def index(key,title):
        v2='API-V2/' in key
        api='v2' if v2 else 'v1'
        owner=re.sub(r'^(?:Class|Module) (?=\w+$)|(?<=\w) (?:Class|Module)$','',title.replace('(Deprecated) ',''))
        if legacy and 'V1_vrVariantSetPtr_module' in key:owner='vrVariantSetPtr'
        isclass='_class_html' in key
        module=key.split('_V1_')[-1].split('_')[0] if not v2 else owner
        if not v2 and not isclass:module=owner
        # Pages of the API folders that explain something instead of declaring a class or module.
        special={'Graphs in VRED':'docs/scenegraphs','Scene Graphs in VRED':'docs/scenegraphs','Scenegraphs in VRED':'docs/scenegraphs',
                 'Python v1 Variables':'docs/v1documentation/variables','VRED Python API v2':'docs/v2-introduction',
                 'Environment Variables for VRED':'docs/guides/EnvironmentVariables_VRED'}.get(owner)
        if not special and not re.fullmatch(r"[A-Za-z_]\w*",owner):
            raise ValueError(f"无法识别的官网标题 {title}")
        if before_2026 and v2 and not special:
            # A few pages carry the title of another class, or repeat a class under a second address.
            file=v2_file(key)
            body=next((s for e,s in pieces(book.page(key)) if s.startswith('class ')),'').removeprefix('class ').split('(')[0]
            if body==file:owner=body
            elif file!=owner and owner in v2_files:special='docs/class_'+file+'-duplicate'
        if before_2026 and v2 and owner in ('vrNodeUtils','vrNodePtr'):
            # Copies of the v1 modules, filed under v2 by mistake. Their functions are indexed as v1.
            special='docs/v1documentation/'+owner+'-in-v2-chapter'
        if special:path=special+'.rst.txt'
        elif v2:path='docs/class_'+owner+'.rst.txt'
        else:path='docs/v1documentation/'+('class_'+module+'_'+owner if isclass else 'module_'+owner)+'.rst.txt'
        lines,marks=render(key,path)
        owner=owner if not isclass or owner==module else module+'.'+owner
        if owner.startswith('vrOpenVR.'):owner=owner.split('.')[1]
        if special:
            toc.append((api,title,path,0))
            return
        start=len(rows)
        base=re.search(r'\(Inherits\s+([A-Za-z_]\w*)',' '.join(lines[2:13]))
        if base and v2 and not (year=='2026' and owner=='vrdAimConstraintNode'):bases[owner]=base[1]
        section=''
        v1_owner=owner
        enum=''
        def add(name,kind,sig,i,end):
            group=lines[i+1:end]
            if name in TYPOS:
                name=TYPOS[name]
                short,bracket,rest=sig.partition('(')
                sig=(name if '.' in short else name.split('.')[-1])+bracket+rest
                corrected.add(name)
            r=dict(api=api,name=name,kind=kind,signature=sig,file=path,line=i+1,end=end)
            if name in bases:r['base']=bases[name]
            if '(Deprecated)' in title or any(DEPRECATED.search(x) for x in [lines[i],*group[:4]]):
                r['deprecated']=True
            if kind in ('method','function','staticmethod','signal','attribute'):
                params=[]
                arrow=re.split(r' (?:→|->) ',sig,maxsplit=1)
                if len(arrow)==2:r['signature'],r['returns']=arrow
                for j,x in enumerate(group):
                    if x in ('Return type:', 'Return type','Returns type','Returns type:') and j+1<len(group):r['returns']=group[j+1].strip()
                    elif x.startswith('Returns: '):r['returns']=re.split(r' [—–] ', x[9:].strip())[0]
                    m=re.match(r'^(?:Parameters?:? )?([\w-]+) \((.+?)\)(?:\s*[–—-]|$)',x)
                    if m and re.search(r'\b'+re.escape(m[1])+r'\b',sig):
                        params.append([m[1],m[2]])
                    elif kind=='attribute' and x.startswith(('Type: ',':type: ')):params.append(['',x.split()[-1]])
                if kind=='attribute' and ': ' in sig:
                    r['signature'],typ=sig.split(': ',1)
                    params=[['',typ]]
                if params:r['types']=params
            rows.append(r)
        if isclass:
            add(owner,'class',owner.split('.')[-1],2,marks[0][0] if marks else len(lines))
        if year=='2026' and owner in ('vrdBaseLightProfile','vrdAimConstraintNode'):
            add(owner,'class',owner,2,marks[0][0] if marks else len(lines))
        summaries={}
        if not v2 and legacy:
            summaryset=set()
            for tr in book.page(key).iter("tr"):
                cells=tr.findall("td")
                if not cells or len(cells)<2:continue
                summaryset.update(s for _,s in pieces(cells[-1]))
            for li in book.page(key).iter("li"):  # Some modules of 2026 list their functions instead.
                if li.find("./a[@class='reference internal']") is not None:summaryset.add(flat(li))
            for idx,s in enumerate(lines):
                if s not in summaryset:continue
                match=re.match(r'^(\w+)\s*(\(.*?\))(?=$| →| ?[A-Z])',s)  # The description may follow on the same line.
                if match and match[1]!='__init__':
                    summaries.setdefault(match[1],(idx,match[1]+match[2]))
        for index,(i,e,raw) in enumerate(marks):
            end=marks[index+1][0] if index+1<len(marks) else len(lines)
            if raw in ('Summary','Functions','Signals','Instance Variables','Attributes','Methods'):
                section=raw
                enum=''
                continue
            sig=raw.removeprefix('(Deprecated) ').strip()
            if sig.startswith("attribute "):
                attr=sig[10:]
                add(owner+'.'+attr,'attribute',attr,i,end)
                continue
            if sig=='classvrdDecoreSettings':sig='class vrdDecoreSettings'
            if year=='2026' and owner=='vrdAimConstraintNode' and sig=='class vrdAimConstraintObject':continue
            if not v2 and sig in summaries and e.get('class')=='epydoc':sig=summaries[sig][1]
            if sig.startswith('class '):
                name=sig[6:].split('(')[0]
                if not v2:
                    v1_owner=owner if name==owner else owner+'.'+name
                    add(v1_owner,'class',sig[6:],i,end)
                    continue
                if name==owner:
                    if index+1<len(marks) and marks[index+1][2]=='class '+owner:continue
                    add(owner,'class',owner,i,end)
                else:
                    enum=name
                    add(owner+'.'+name,'enum',name,i,end)
                    if legacy and owner=='vrGPUTypes':
                        for item in lines[i+1:end]:
                            for atom in item.split():
                                add(owner+'.'+name+'.'+atom,'data',atom,i+1,end)
                continue
            if v2 and e.tag=="li" and not enum:
                if owner=='vrMaterialEntryType':
                    add(owner+'.'+sig,'data',sig,i,end)
                continue
            if v2 and enum and not sig.startswith(owner+'.'):
                value=sig.removesuffix('()')
                if ' ' in value:
                    # The description follows on the same line, in 2022 also without a space.
                    label=next((flat(x) for x in e if x.tag in ('strong','code','em')),'')
                    value=label if label.isidentifier() and value.startswith(label) else value.split()[0]
                add(owner+'.'+enum+'.'+value,'data',value,i,end)
                continue
            if legacy and sig.startswith(owner+'.') and '(' not in sig and i+1<end:
                rest=re.match(r'^(\w*\([^)]*\))',lines[i+1])
                if rest:sig+=rest[1]
            if '(' not in sig and e.tag!='dt' and not sig.startswith(owner+'.'):continue
            sig=re.sub(r'(\w)\s+\(',r'\1(',sig,count=1)
            sig=re.sub(r'\s*\((?:Constructor|Class method|Static method)\)$','',sig)
            kind='signal' if section=='Signals' else 'method'
            if '(' not in sig:kind='attribute' if ':' in sig or section=='Instance Variables' else 'data'
            if sig.startswith('static '):
                kind='staticmethod'
                sig=sig[7:]
            if not v2:
                sig=sig.removeprefix(owner+'.')
                if legacy and sig.startswith('__init__('):
                    sig=owner.split('.')[-1]+sig[8:]
                    name=owner
                    kind='class'
                else:name=v1_owner+'.'+sig.split('(')[0].split(':')[0].strip()
            else:
                name=sig.split('(')[0].split(':')[0].strip()
                if '.' not in name:name=owner+'.'+name
            add(name,kind,sig,i,end)
        if before_2026 and v2 and len(lines)>3 and not any(r['kind']=='class' and r['name']==owner for r in rows[start:]):
            add(owner,'class',owner,2,marks[0][0] if marks else len(lines))
        indexed={r['name'] for r in rows[start:]}
        # In 2026 the page of this class repeats another one, so its functions are not those of the class.
        if v2 and 'Summary' in lines and not (year=='2026' and owner=='vrdAimConstraintNode'):
            summary_start=lines.index('Summary')+1
            for idx in range(summary_start,len(lines)):
                val=lines[idx]
                if val in ('Functions','Signals','Instance Variables'):break
                if not re.fullmatch(r'\w+\([^()]*\)(?: → '+(r'[\w.\[\], ]+' if legacy else r'[\w.]+')+')?',val):continue
                keyname=owner+'.'+val.split('(')[0]
                if legacy and keyname.split('.')[-1] in MISSPELLED:continue
                if keyname not in indexed:
                    add(keyname,'signal' if 'Signals:' in lines[summary_start:idx] else 'method',owner+'.'+val,idx,idx+1)
                    rows[-1]['summary_only']=True
        if legacy and owner=='vrdWebEngine':
            for i,s in enumerate(lines):
                if s.strip()=='class TextureSlotType':add(owner+'.TextureSlotType','enum','TextureSlotType',i,i+1)
                if s.strip() in ('Diffuse','Incandescence','DiffuseAndIncandescence'):
                    add(owner+'.TextureSlotType.'+s.strip(),'data',s.strip(),i,i+1)
        if not v2:
            for member,(i,sig) in summaries.items():
                name=owner+'.'+member
                if name not in indexed and member!=owner.split('.')[-1] and not member.startswith('__'):
                    add(name,'method',sig,i,i+1)
                    rows[-1]['summary_only']=True
        if not v2 and not isclass:
            # Constants stand in the summary only. A few functions stand there without parentheses.
            plain={next(pieces(td[-1]),(None,''))[1] for td in (tr.findall('td') for tr in book.page(key).iter('tr')) if len(td)>1}
            indexed={r['name'] for r in rows[start:]}
            constants=False
            for i,s in enumerate(lines):
                value=re.fullmatch(r'>?(\w+) = (-?[\w.]+),?',s) if constants else None
                constants=bool(value) or s.rstrip(':')=='Variables'
                name=re.sub(r'^_AO_','VR_AO_',value[1]) if value else s  # One name is cut off on the page.
                if owner+'.'+name in indexed or name==owner or name.startswith('__') or not (value or s in plain and s.isidentifier()):continue
                indexed.add(owner+'.'+name)
                add(owner+'.'+name,'attribute' if value else 'method',name+' = '+value[2] if value else s,i,i+1 if value else i+2)
                rows[-1]['summary_only']=True
        toc.append((api,title+(' (class)' if isclass else ''),path,len(rows)-start))

    for key,title in catalog.items():index(key,title)
    for key,path in [('v1.html','docs/v1documentation/v1-overview.rst.txt'),('v2.html','docs/v2-overview.rst.txt'),('WhatsNew.html',notes_path),('Examples.html','docs/examples.rst.txt')]:
        if key in book.pages:render(key,path)
    blocks=0
    sample_links=[]
    for key,title in sorted(examples.items()):
        path='examples/'+key.split('/',1)[1].replace('VRED_Python_Documentation_Python_Examples_','')[:-5]+'.md'
        el,url=load(key,path)
        lines=['# '+title,'',f'[Autodesk VRED {year}]('+url+')','']
        for e,s in pieces(el):
            if e.tag=='pre':
                lang=next(iter(e),e).get('class','').split(' ')[0].removeprefix('lang-')
                if lang not in ('python','javascript','html','xml','css','json'):lang=''
                lines+=['````'+lang,s,'````','']
                blocks+=1
            elif e.tag!='h1':lines.extend([s,''])
        write(path,'\n'.join(lines)+'\n')
        sample_links.append(f'- [{title}]({path})')
    guide_links=[]
    for key,title in sorted(guides.items(),key=lambda item:item[1].lower()):
        name=key.removesuffix('.html').removesuffix('_html')
        for prefix in ('VRED_Python_Documentation_','VRED_Reference_Material_'):name=name.removeprefix(prefix)
        path='docs/guides/'+name+'.rst.txt'
        render(key,path)
        guide_links.append(f'- [{title}]({path})')
    write('api.jsonl',''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in rows))
    dump('inheritance.json',bases)
    dump('sources.json',sources)
    if len(sources)!=len(book.pages)+len(catalog)+len(examples)+len(guides):
        raise ValueError("处理后的页面数量与官网目录不符")
    symbols={r["name"] for r in rows}
    needed={"vrNodeService.findNode","vrdNode.getName"}|({"vrScenegraphService.getSelectedNodes"} if int(year)>=2023 else set())
    kinds=collections.Counter((r["api"],r["kind"]) for r in rows)
    # API v2 was still small in the first years.
    methods2,methods1,data2={"2021":(1500,1900,250),"2022":(1800,1900,320)}.get(year,(3000,1100,550))
    if (not needed <= symbols or kinds["v2","method"] < methods2 or kinds["v1","method"] < methods1
            or kinds["v2","data"] < data2 or not blocks):
        raise ValueError("未能完整识别 API，官网可能变更了页面格式。未发布此版本。")
    warnings=["官网文档不含安装包的 .pyi 类型声明和配套 UI。"]
    if version == year:
        warnings.append("按年度收录，未确认精确补丁版本。")
    if notes_path not in sources:
        warnings.append(f"官网没有 {year} 年度的 Python API 更新说明，API 页面也未标明对应的小版本。")
    if not guides:
        warnings.append("未能取得官网的说明文章目录，仅收录 API 与示例。")
    if book.missing:
        warnings.append(f"示例概览中有 {len(book.missing)} 个链接不在子目录中，详见在线概览。")
    origin=(f"小版本按[官网更新说明]({notes_path})的最高发布标题标记，" if notes_path in sources else
            f"官网没有提供该年度的 Python API 更新说明，因此只标到年度。该年度帮助最后列出的发行版是 {LAST_RELEASE.get(year,year)}，但 API 页面没有标明对应的小版本，")
    notes=f"""# VRED {version} · Autodesk Help

本资料来自 Autodesk VRED {year} 年度英文帮助。{origin}不能保证适用于所有补丁或最早的小版本。

- [API v2](docs/v2-overview.rst.txt) · [API v1](docs/v1documentation/v1-overview.rst.txt) · [示例](docs/examples.rst.txt) · [逐页来源](sources.json)
- 运行 `python3 lookup.py vrNodeService.findNode --detail` 查看本地行号和详情。网页转换为文本后保留来源链接。标有 `summary_only` 的声明仅见于摘要，不能推断全部类型及重载。
- 官网与安装包的组织方式有差异，特别是 v1 的全局函数、类与方法。对比结果需要核实。此资料不包含运行库或 .pyi，未在对应宿主中实测。示例可能更改场景，执行前请检查。
"""
    if year=="2026":
        notes+="\n2026 年帮助中个别标题与正文不符，包括 vrdAimConstraintNode、vrdGPUInfo 和 vrVariantSetPtr。插件入口请使用宿主注入的服务，避免显式导入服务单例。\n"
    if year=="2022":
        notes+="\n官网 2022 年目录里 vrdCameraCollider 的链接指向了 vrdCameraNode，因此缺少这个类的页面。查不到不代表 2022 没有它，2021 和 2023 都有收录。\n"
    if corrected:
        notes+="\n官网把以下名称的标题写错了，索引已按同页摘要和其他年度改正，请以索引为准：\n"+"、".join(sorted(corrected))+"。\n"
    notes+="\n"
    for api,head in [('v2','API v2'),('v1','API v1')]:
        notes+=f'## {head}\n\n| 页面 | 声明数 | 来源 |\n|---|---:|---|\n'
        for a,title,path,count in sorted(toc,key=lambda item:item[2].lower()):
            if a==api:notes+=f"| [{title}]({path}) | {count} | [Autodesk]({sources[path]['url']}) |\n"
        notes+='\n'
    if guide_links:notes+='## 说明文章\n\n'+'\n'.join(guide_links)+'\n\n'
    write('API_MAP.md',notes+'## 示例\n\n'+'\n'.join(sample_links)+'\n')
    stats=dict(release=version, build="", python="未核实", qt="未核实",
               identified_by=f"Autodesk Help {year} ENU", source_type="autodesk_help",
               source_index="sources.json", year=year, warnings=warnings, unmatched_examples=book.missing,
               release_notes=notes_path if notes_path in sources else "", docs=len(sources), example_blocks=blocks,
               v2_pages=sum(a=="v2" for a, *_ in toc), v1_pages=sum(a=="v1" for a, *_ in toc),
               example_pages=len(examples),guide_pages=len(guides),converter=CONVERTER,stub_files=0,directives=len(rows),
               kinds=collections.Counter(r["kind"] for r in rows),summary_only=sum(1 for r in rows if r.get("summary_only")))
    dump("inventory.json",stats)
    write("lookup.py", Path(__file__).with_name("lookup.py").read_text("utf8"))
    return stats
