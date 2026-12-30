"""One immutable source interval per attempt. Authorization and editorial review are separate."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from . import assets, candidate, comparison, generation, project, review
from .storage import child, copy_checked, digest, identifier, lock, read_json, write_json


def register(commands):
    sub=commands.add_parser('assist',help='模型辅助、同帧对照与独立候选审批').add_subparsers(
        dest='operation',required=True)
    prep=sub.add_parser('prepare',help='检查单镜参数及素材，仅写入本地方案')
    prep.add_argument('run')
    prep.add_argument('--name',required=True)
    prep.add_argument('--plan',type=Path,required=True)
    demo=sub.add_parser('demo',help='两部原片回环与反例，不生成或提交素材')
    demo.add_argument('runs',nargs=2)
    demo.add_argument('--name',required=True)
    guide=sub.add_parser('guide',help='显式制作无声参考片，会启动 Blender 并编码')
    guide.add_argument('run')
    for key,kind in [('name',str),('shot',str),('first',int),('last',int)]:
        guide.add_argument('--'+key,required=True,type=kind)
    guide.add_argument('--kind',choices=('clay','depth'),required=True)
    guide.add_argument('--hold-boundary',action='store_true')
    guide.add_argument('--confirm',action='store_true')
    sub.add_parser('ledger',help='按尝试统计实际花费及采用时长')
    for name in ['demo-check','status','authorize','cancel','send','poll','reconcile','settle','receive','decide']:
        cmd=sub.add_parser(name)
        cmd.add_argument('name')
        if name in ('authorize','cancel','send','decide','reconcile','settle'):
            cmd.add_argument('--token',required=True)
        if name=='authorize':
            cmd.add_argument('--confirm-urls',action='store_true',help='已核实云端地址与本地参考逐项一致')
            cmd.add_argument('--scope',required=True,choices=['cloud','local'])
            cmd.add_argument('--limit-fen',type=int,required=True)
        if name=='send':
            cmd.add_argument('--confirm',action='store_true')
        if name=='receive':
            cmd.add_argument('--file',type=Path,required=True)
            cmd.add_argument('--job-id',help='手工核对候选文件与服务回执的任务号，manual 省略')
        if name in ('receive','settle'):
            cmd.add_argument('--actual-fen',type=int,required=True)
            cmd.add_argument('--work-minutes',type=int)
        if name in ('reconcile','settle'):
            cmd.add_argument('--note',required=True)
        if name=='reconcile':
            cmd.add_argument('--job-id',required=True)
        if name=='decide':
            cmd.add_argument('--decision',choices=('accept','reject'),required=True)
            cmd.add_argument('--note',required=True)
            cmd.add_argument('--confirm-quality',action='store_true')


def _folder(runs,name):
    return child(runs,'assist',identifier(name,64))


def _record(root,row,state,**fields):
    row.update(fields,state=state)
    row['history'].append(dict(state=state,at=datetime.now(timezone.utc).isoformat(),
                               note=fields.get('note','')))
    write_json(child(root,'attempt.json'),dict(row,sha256=review._fingerprint(row)))


def _receipt(root,row):
    plan=row['plan']
    result=dict(name=row['name'],token=review._fingerprint(row),state=row['state'],
                scope=plan['request']['scope'],model=plan['model'],target=plan['target'],
                estimate_fen=plan['estimate_fen'],limit_fen=plan['limit_fen'],
                actual_fen=row.get('actual_fen'),history=row['history'],
                manifest=str(root/'attempt.json'),task=row.get('task'),usage=row.get('usage',{}),
                inputs=plan['request']['inputs'],problem=plan['problem'],keep=plan['keep'],
                work_minutes=row.get('work_minutes'))
    if 'report' in row:
        result.update(page=str(root/'index.html'),passed=row['report']['passed'],
                      errors=row['report']['errors'],warnings=row['report']['warnings'])
    return result


def _source(run):
    f=review.inspect_run(run,{})
    if f['valid']!=f['total'] or not f['video']:
        raise ValueError('需要完整正式帧和已验收的基准成片')
    return f


def _budget(x):
    return project.integer(x,'金额（人民币分）',0,10**9)


def _description(text):
    project.text(text,'制作说明')
    if len(text)>16000 or '://' in text:
        raise ValueError('文字过长或包含地址，请勿在说明中写入素材 URL 或凭据')


def _target(f,spec):
    shot=identifier(spec.get('shot'))
    selected=next((s for s in f['shots'] if s['id']==shot),None)
    if not selected:
        raise ValueError('未知镜头')
    count=selected['last']-selected['first']+1
    first=project.integer(spec.get('first',1),'镜内首帧',1,count)
    last=project.integer(spec.get('last',count),'镜内末帧',first,count)
    return dict(run=f['run'],basis=f['evidence'],movie_sha256=f['video']['sha256'],title=f['title'],shot=shot,
                first=first,last=last,start=selected['first']+first-1,end=selected['first']+last-1,
                **{k:f['render'][k] for k in ('width','height','fps')})


def prepare(runs,args):
    root=_folder(runs,args.name)
    if root.exists():
        raise FileExistsError('每次尝试需要独立名称')
    spec=read_json(args.plan)
    words={'problem','prompt','origin','rights','model'}
    required=words|{'shot','keep','estimate_fen','limit_fen'}
    extra={'first','last','reference','images','resolution','ratio','steps','seed','endpoint'}
    if not required <= spec.keys() or spec.keys()-required-extra:
        raise ValueError('方案字段缺失或未知，请核对模型辅助方案')
    for field in words:
        _description(spec[field])
    if not isinstance(spec['keep'],list) or not 1<=len(spec['keep'])<=32:
        raise ValueError('请列出必须保留的可见要求')
    for text in spec['keep']:
        _description(text)
    if _budget(spec['estimate_fen'])>_budget(spec['limit_fen']):
        raise ValueError('单次预计费用超过上限')
    f=_source(child(runs,identifier(args.run,80)))
    target=_target(f,spec)
    root.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root.parent,prefix='.attempt-') as tmp:
        stage=Path(tmp)
        request=generation.prepare(stage,spec,args.plan.absolute().parent,target)
        plan={k:spec[k] for k in words|{'estimate_fen','limit_fen','keep'}}
        plan.update(target=target,request=request)
        row=dict(schema=1,name=args.name,plan=plan,history=[])
        _record(stage,row,'planned')
        stage.rename(root)
    return _receipt(root,row)


def _read(root, *, check_media=True):
    row=read_json(child(root,'attempt.json'))
    token=row.pop('sha256',None)
    if row['schema']!=1 or row['name']!=root.name or token!=review._fingerprint(row):
        raise ValueError('尝试记录与目录不符')
    if 'authorized_plan' in row and row['authorized_plan']!=review._fingerprint(row['plan']):
        raise ValueError('授权后方案发生变化，请新建尝试')
    if not check_media:
        return row
    generation.check_inputs(root,row['plan']['request'])
    if 'report' in row:
        if (row['report']['media']['sha256']!=digest(child(root,'candidate.mp4'))
                or row['page_sha256']!=digest(child(root,'index.html'))):
            raise ValueError('候选或对照内容已改变')
    return row


def _minutes(value):
    return None if value is None else project.integer(value,'工作分钟数',0,10**6)


def _receive(root,row,args,run):
    spec=row['plan']
    manual=spec['request']['scope']=='manual'
    if row['state']!=('planned' if manual else 'succeeded'):
        raise ValueError('任务状态不允许接收，不能覆盖或复用旧任务')
    if (manual and args.job_id is not None) or (not manual and row['task']!=args.job_id):
        raise ValueError('请按回执复核候选文件并提供对应的任务号，手工导入请省略')
    cost=_budget(args.actual_fen)
    minutes=_minutes(args.work_minutes)
    t=spec['target']
    # Compare the frozen copy, not the working file outside this attempt.
    with TemporaryDirectory(dir=root,prefix='.intake-') as tmp:
        staged=Path(tmp)/'candidate.mp4'
        if args.file.suffix.lower()!='.mp4':
            raise ValueError('仅支持本地 MP4 候选')
        src=assets._source(args.file)
        copy_checked(src, staged, digest(src))
        report=candidate.inspect(staged,child(run,'film.mp4'),t['start'],t['end'])
        if report['source']['sha256']!=t['movie_sha256']:
            raise ValueError('接收期间原片已变化')
        reasons=list(report['errors'])
        if not report['passed'] and not reasons:
            reasons.append('技术检查未通过')
        if not report['comparison'] or report['comparison'].get('identical_pixels',True):
            reasons.append('缺少可验证的不同画面，不可采用')
        if cost>spec['limit_fen']:
            reasons.append('实际费用超过批准额度')
        item=dict(title=t['title'],source='../../'+run.name+'/film.mp4',candidate='candidate.mp4',
                  first=t['start'],last=t['end'],fps=t['fps'],report=report,negative=reasons,
                  providers=[],model=spec['model'],actual_fen=cost,problem=spec['problem'],keep=spec['keep'])
        page=Path(tmp)/'index.html'
        comparison.page(page,row['name'],[item])
        for asset in [staged,page]:
            path=child(root,asset.name)
            if path.exists():
                raise FileExistsError('已有候选，拒绝覆盖')
            asset.rename(path)
    _record(root,row,'invalid' if reasons else 'review',actual_fen=cost,report=report,
            blockers=reasons,page_sha256=digest(child(root,'index.html')),work_minutes=minutes)


def _action(root,row,args,run):
    state=row['state']
    spec=row['plan']
    request=spec['request']
    op=args.operation
    if op in ('authorize','cancel','send','decide','reconcile','settle') and args.token!=review._fingerprint(row):
        raise ValueError('决定已过期，请重新查看当前版本')
    if op=='authorize':
        if state!='planned' or args.scope!=request['scope'] or args.limit_fen!=spec['limit_fen']:
            raise ValueError('需确认相同的任务范围、版本与费用上限')
        if args.scope=='cloud' and not args.confirm_urls:
            raise ValueError('需逐项核对云端参考与本地版本')
        generation.pre_send(request)
        _record(root,row,'authorized',authorized_plan=review._fingerprint(spec),
                urls_confirmed=args.confirm_urls)
    elif op=='cancel':
        if state not in ('planned','authorized'):
            raise ValueError('已提交任务不能用本地撤销代替远端取消')
        _record(root,row,'cancelled')
    elif op=='send':
        if (state!='authorized' or not args.confirm or row.get('authorized_plan')!=review._fingerprint(spec)
                or (request['scope']=='cloud' and not row.get('urls_confirmed'))):
            raise ValueError('需要一次明确批准和单独的发送确认')
        generation.preflight(request)
        # Persist the uncertain state before any external side effect.
        _record(root,row,'uncertain')
        try:
            task=generation.send(root,request)
        except Exception:
            raise ValueError('提交结果未知，先核对服务方，不自动重发') from None
        _record(root,row,'submitted',task=task)
    elif op=='poll':
        if state not in ('submitted','pending'):
            raise ValueError('没有等待查询的任务')
        result=generation.query(request['scope'],spec['model'],row['task'])
        _record(root,row,**result)
    elif op=='reconcile':
        if state!='uncertain':
            raise ValueError('只有提交结果未知时才可回填已核实的任务号')
        _description(args.note)
        task=generation.validate_task(request['scope'],args.job_id)
        _record(root,row,'submitted',task=task,note=args.note)
    elif op=='settle':
        if state not in ('failed','uncertain','succeeded'):
            raise ValueError('仅可为失败、提交未知或放弃接收的任务结算一次')
        _description(args.note)
        _record(root,row,'closed',actual_fen=_budget(args.actual_fen),note=args.note,
                work_minutes=_minutes(args.work_minutes))
    elif op=='receive':
        _receive(root,row,args,run)
    elif op=='decide':
        _description(args.note)
        if state not in ('review','accepted','rejected'):
            raise ValueError('该结果未通过技术验收，不能作出采用决定')
        if args.decision=='accept' and not args.confirm_quality:
            raise ValueError('需明确核实保留项、主体、动作、遮挡、时间和实际画质提升')
        _record(root,row,'accepted' if args.decision=='accept' else 'rejected',note=args.note)


def ledger(runs):
    area=child(runs,'assist')
    rows=[]
    versions={}
    for folder in sorted(area.iterdir()) if area.exists() else ():
        if folder.name.startswith('.'):
            continue
        row=_read(_folder(runs,folder.name),check_media=False)
        spec=row['plan']
        target=spec['target']
        state=row['state']
        if state=='accepted':
            try:
                _read(folder)
                name=target['run']
                if name not in versions:
                    versions[name]=_source(child(runs,identifier(name,80)))['evidence']
                if versions[name]!=target['basis']:
                    state='stale'
            except (ValueError,OSError,RuntimeError):
                state='stale'
        rows.append(dict(name=folder.name,state=state,model=spec['model'],work_minutes=row.get('work_minutes'),
                         estimate_fen=spec['estimate_fen'],actual_fen=row.get('actual_fen'),
                         adopted_seconds=(target['last']-target['first']+1)/target['fps']
                                         if state=='accepted' else 0))
    return dict(attempts=rows,known_fen=sum(x['actual_fen'] or 0 for x in rows),
                unsettled=sum(x['state'] in ('submitted','uncertain','pending','succeeded','failed') for x in rows),
                work_minutes=sum(x['work_minutes'] or 0 for x in rows),
                rejected=sum(x['state'] in ('invalid','rejected','failed','closed') for x in rows),
                adopted_seconds=sum(x['adopted_seconds'] for x in rows))


def command(runs,args):
    op=args.operation
    if op=='demo':
        return comparison.demo(runs,args.runs,args.name)
    if op=='demo-check':
        return comparison.verify_demo(runs,args.name)
    if op=='ledger':
        return ledger(runs)
    if op=='guide':
        if not args.confirm:
            raise ValueError('参考片需要单独的制作确认')
        from . import guides
        return guides.make(child(runs,identifier(args.run,80)),args.shot,args.first,args.last,
                           args.kind,args.name,hold_boundary=args.hold_boundary)
    if op=='prepare':
        return prepare(runs,args)
    root=_folder(runs,args.name)
    if not root.is_dir():
        raise ValueError('尝试不存在')
    with lock(root):
        accounting=op in ('poll','reconcile','settle','cancel','status')
        row=_read(root,check_media=not accounting)
        t=row['plan']['target']
        run=child(runs,identifier(t['run'],80))
        if not accounting and _source(run)['evidence']!=t['basis']:
            raise ValueError('源运行或正式画面已改变')
        _action(root,row,args,run)
        result=_receipt(root,row)
        if op=='status':
            try:
                _read(root)
                result['source_current']=_source(run)['evidence']==t['basis']
            except (ValueError,OSError,RuntimeError):
                result['source_current']=False
        if 'blockers' in row:
            result['blockers']=row['blockers']
        return result


def bind(run,basis,names,clips):
    """Bind only accepted, unchanged and non-overlapping shot intervals."""
    if not isinstance(names,list):
        raise ValueError('替换清单须为数组')
    result=[]
    for name in names:
        row=_read(_folder(run.parent,name))
        t=row['plan']['target']
        if row['state']!='accepted' or row.get('blockers') or t['basis']!=basis or t['run']!=run.name:
            raise ValueError('候选未获准、已退回或来源不符')
        hits=[c for c in clips if c['shot']==t['shot'] and c['in']<=t['last'] and c['out']>=t['first']]
        if not hits or any(c['in']>t['first'] or c['out']<t['last'] for c in hits):
            raise ValueError('剪辑段必须完整包含选中的替换区间')
        if any(r['shot']==t['shot'] and r['first']<=t['last'] and r['last']>=t['first'] for r in result):
            raise ValueError('候选替换区间重叠')
        result.append(dict(name=name,shot=t['shot'],first=t['first'],last=t['last'],
                           start=t['start'],end=t['end'],model=row['plan']['model'],
                           actual_fen=row['actual_fen'],decision=review._fingerprint(row),
                           sha256=row['report']['media']['sha256'],
                           path='../../assist/'+name+'/candidate.mp4'))
    return result


def validate_bindings(run,basis,records,clips=None):
    if clips is None:
        clips=[{'shot':r['shot'],'in':r['first'],'out':r['last']} for r in records]
    if bind(run,basis,[r['name'] for r in records],clips)!=records:
        raise ValueError('候选审核状态或源版本已改变')
