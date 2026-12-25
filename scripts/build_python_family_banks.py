"""Build and verify the 36 from-scratch Python-family track_code problems (12 each: python, data_analyst, ai_data_science)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def _run_py(code: str, stdin_data: str) -> str:
    proc = subprocess.run(
        [sys.executable, "-c", code],
        input=stdin_data,
        text=True,
        capture_output=True,
        timeout=5,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Reference failed rc={proc.returncode}\nSTDERR:\n{proc.stderr}")
    return proc.stdout.strip()


def _make_problem(
    track: str,
    category: str,
    primary_skill: str,
    title: str,
    concept_tag: str,
    concept_tags: list[str],
    difficulty_level: int,
    estimated_minutes: int,
    statement: str,
    input_format: str,
    output_format: str,
    reference_solution: str,
    approach_notes: str,
    sample_inputs: list[str],
    hidden_inputs: list[str],
) -> dict:
    sample_cases = [{"input": s, "output": _run_py(reference_solution, s)} for s in sample_inputs]
    hidden_cases = [{"input": h, "output": _run_py(reference_solution, h)} for h in hidden_inputs]
    return {
        "track": track,
        "category": category,
        "problem_type": "python",
        "slot": "track_code",
        "language": "python",
        "estimated_minutes": estimated_minutes,
        "concept_tag": concept_tag,
        "concept_tags": concept_tags,
        "difficulty": "hard" if difficulty_level >= 5 else "medium",
        "difficulty_level": difficulty_level,
        "primary_skill": primary_skill,
        "title": title,
        "statement": f"Python 3 (write from scratch; no starter code). {statement}",
        "input_format": input_format,
        "output_format": output_format,
        "constraints": "Deterministic stdin/stdout; standard execution limits apply.",
        "starter_code": "",
        "reference_solution": reference_solution,
        "approach_notes": approach_notes,
        "sample_cases": sample_cases,
        "hidden_cases": hidden_cases,
    }


def _python_problems() -> list[dict]:
    p = []
    # 1. LRU Cache commands
    p.append(_make_problem(
        "python", "coding", "Python",
        "LRU Cache Command Processor", "py_lru_cache", ["caching", "data_structures"], 5, 18,
        "Implement an LRU cache driven by commands. First line: capacity C. Remaining lines: 'PUT k v' or 'GET k'. Print value or -1 for each GET.",
        "Line 1: integer C. Following lines: PUT k v or GET k.",
        "One integer per GET command.",
        "import sys\nfrom collections import OrderedDict\nlines=[l.strip() for l in sys.stdin if l.strip()]\ncap=int(lines[0])\nod=OrderedDict()\nfor l in lines[1:]:\n parts=l.split()\n if parts[0]=='PUT':\n  k,v=parts[1],int(parts[2])\n  if k in od: od.move_to_end(k)\n  od[k]=v\n  if len(od)>cap: od.popitem(last=False)\n elif parts[0]=='GET':\n  k=parts[1]\n  if k in od:\n   od.move_to_end(k); print(od[k])\n  else: print(-1)\n",
        "Use OrderedDict.move_to_end and popitem(last=False) for O(1) LRU operations.",
        ["2\nPUT a 1\nPUT b 2\nGET a\nPUT c 3\nGET b\nGET c", "1\nPUT x 10\nPUT y 20\nGET x\nGET y"],
        ["2\nGET missing", "2\nPUT a 1\nPUT a 9\nGET a", "3\nPUT a 1\nPUT b 2\nPUT c 3\nGET a\nPUT d 4\nGET b\nGET a",
         "2\nPUT a 1\nPUT b 2\nGET b\nPUT c 3\nGET a\nGET b", "1\nPUT a 5\nPUT a 7\nGET a", "2\nPUT k1 0\nGET k1\nPUT k2 1\nPUT k3 2\nGET k1"],
    ))
    # 2. Task scheduler topological sort + cycle
    p.append(_make_problem(
        "python", "coding", "Python",
        "Task Dependency Scheduler With Cycle Detection", "py_topological_sort", ["graphs", "scheduling"], 5, 18,
        "Given tasks and directed edges 'u->v' (u before v), output lexicographically smallest valid execution order joined by commas, or CYCLE if impossible.",
        "Line 1: comma-separated task names. Remaining lines: u->v.",
        "Comma-separated order or CYCLE.",
        "import sys,heapq\nlines=[l.strip() for l in sys.stdin if l.strip()]\ntasks=lines[0].split(',')\nadj={t:[] for t in tasks}; indeg={t:0 for t in tasks}\nfor l in lines[1:]:\n u,v=l.split('->')\n adj[u].append(v); indeg[v]+=1\nh=[t for t in tasks if indeg[t]==0]; heapq.heapify(h)\nout=[]\nwhile h:\n cur=heapq.heappop(h); out.append(cur)\n for nxt in adj[cur]:\n  indeg[nxt]-=1\n  if indeg[nxt]==0: heapq.heappush(h,nxt)\nprint(','.join(out) if len(out)==len(tasks) else 'CYCLE')\n",
        "Kahn's algorithm with a min-heap for deterministic lexicographical order.",
        ["a,b,c\na->b\nb->c", "a,b\na->b\nb->a"],
        ["d,b,a,c", "a,b,c,d\na->c\nb->c\nc->d", "a,b,c\na->b\nb->c\nc->a",
         "x,y,z\nz->y\ny->x", "m,n,p,q\nm->p\nn->p", "solo"],
    ))
    # 3. Sliding-window rate limiter
    p.append(_make_problem(
        "python", "coding", "Python",
        "Per-User Sliding Window Rate Limiter", "py_rate_limiter", ["systems", "sliding_window"], 4, 16,
        "Line 1: limit L and window W (inclusive span: t - prev < W). Each next line: 'user ts' in non-decreasing ts order. Print ALLOW or DENY.",
        "Line 1: L W. Following lines: user timestamp.",
        "ALLOW or DENY per request line.",
        "import sys\nfrom collections import deque,defaultdict\nlines=[l.strip() for l in sys.stdin if l.strip()]\nL,W=map(int,lines[0].split())\nq=defaultdict(deque)\nfor l in lines[1:]:\n u,ts=l.split(); t=int(ts)\n dq=q[u]\n while dq and t-dq[0]>=W: dq.popleft()\n if len(dq)<L: dq.append(t); print('ALLOW')\n else: print('DENY')\n",
        "Maintain per-user deque of accepted timestamps and evict expired entries.",
        ["2 10\nu1 0\nu1 5\nu1 6\nu1 10", "1 5\na 1\nb 1\na 5\na 6"],
        ["2 5\nu 0\nu 0\nu 0", "1 10\nu 100\nu 109\nu 110", "3 4\nx 1\nx 2\nx 3\nx 4\nx 5",
         "2 1\nu 1\nu 1\nu 1\nu 2", "1 100\na 1\nb 2\nc 3", "2 6\nu 0\nu 5\nu 6\nu 10"],
    ))
    # 4. Log analyzer top-K error routes
    p.append(_make_problem(
        "python", "coding", "Python",
        "Top-K Error Routes Log Analyzer", "py_log_analyzer", ["parsing", "heaps"], 4, 15,
        "Line 1: K. Remaining lines: 'STATUS ROUTE'. Count routes with STATUS >= 500 and print top K as 'ROUTE:COUNT' sorted by (-count, route).",
        "Line 1: integer K. Remaining lines: status route.",
        "Top K lines formatted as route:count.",
        "import sys\nfrom collections import Counter\nlines=[l.strip() for l in sys.stdin if l.strip()]\nk=int(lines[0])\nc=Counter()\nfor l in lines[1:]:\n st,rt=l.split()\n if int(st)>=500: c[rt]+=1\nfor rt,cnt in sorted(c.items(), key=lambda x:(-x[1],x[0]))[:k]:\n print(f'{rt}:{cnt}')\n",
        "Filter 5xx statuses, count by route, sort by (-count, route).",
        ["2\n500 /a\n200 /b\n503 /a\n500 /c", "1\n502 /z\n500 /a"],
        ["3\n200 /ok\n500 /err\n404 /nf", "2\n500 /x\n500 /x\n500 /y\n500 /y\n500 /a", "1\n500 /api/v1",
         "2\n499 /a\n500 /b\n501 /b\n504 /c", "5\n500 /a\n500 /b", "2\n503 /p\n503 /q\n503 /r"],
    ))
    # 5. JSON path flattening
    p.append(_make_problem(
        "python", "coding", "Python",
        "Flatten Nested JSON Object", "py_json_flatten", ["json", "recursion"], 4, 16,
        "Read one JSON object from stdin and flatten nested dicts with '.' separator (lists become 'key[0]'). Print 'path=value' sorted by path.",
        "Single JSON object on stdin.",
        "Sorted path=value lines.",
        "import sys,json\ndata=json.loads(sys.stdin.read())\nout={}\ndef walk(node,prefix):\n if isinstance(node,dict):\n  for k,v in node.items(): walk(v,f'{prefix}.{k}' if prefix else k)\n elif isinstance(node,list):\n  for i,v in enumerate(node): walk(v,f'{prefix}[{i}]')\n else: out[prefix]=json.dumps(node) if isinstance(node,(bool,type(None))) else str(node)\nwalk(data,'')\nfor k in sorted(out): print(f'{k}={out[k]}')\n",
        "Recurse over dicts and lists, emitting deterministic leaf paths.",
        ['{"a":{"b":1},"c":[10,20]}', '{"x":true,"y":null}'],
        ['{"z":1,"a":2}', '{"arr":[{"k":"v"}]}', '{"a":{"b":{"c":"hi"}}}',
         '{"n":0,"f":false}', '{"u":{"v":[1,2]}}', '{"k":"val"}'],
    ))
    # 6. Merge overlapping intervals
    p.append(_make_problem(
        "python", "coding", "Python",
        "Merge Overlapping Maintenance Windows", "py_merge_intervals", ["intervals", "sorting"], 4, 15,
        "Each line is 'start,end'. Merge overlapping or touching intervals and print merged 'start,end' sorted by start.",
        "Lines of start,end integer pairs.",
        "Merged sorted start,end lines.",
        "import sys\nivs=[tuple(map(int,l.split(','))) for l in sys.stdin if l.strip()]\nivs.sort()\nout=[]\nfor s,e in ivs:\n if out and s<=out[-1][1]: out[-1]=(out[-1][0],max(out[-1][1],e))\n else: out.append((s,e))\nfor s,e in out: print(f'{s},{e}')\n",
        "Sort by start time and greedily merge when next start <= current end.",
        ["1,4\n2,6\n8,10", "5,7\n1,3\n3,5"],
        ["1,10\n2,3\n4,5", "10,12\n1,2", "0,0\n0,1", "1,2\n3,4\n5,6", "4,8\n1,5\n7,9", "2,2"],
    ))
    # 7. Expression evaluator (+ - * / with precedence)
    p.append(_make_problem(
        "python", "coding", "Python",
        "Integer Arithmetic Expression Evaluator", "py_expr_eval", ["parsing", "stack"], 5, 18,
        "Evaluate an integer expression containing +, -, *, / (truncating toward zero) without using eval().",
        "One arithmetic expression line.",
        "Single integer result.",
        "import sys\ns=sys.stdin.read().replace(' ','').strip()\nstack=[]; num=0; op='+'\nfor i,ch in enumerate(s):\n if ch.isdigit(): num=num*10+int(ch)\n if (not ch.isdigit()) or i==len(s)-1:\n  if op=='+': stack.append(num)\n  elif op=='-': stack.append(-num)\n  elif op=='*': stack.append(stack.pop()*num)\n  elif op=='/': stack.append(int(stack.pop()/num))\n  op=ch; num=0\nprint(sum(stack))\n",
        "Single-pass stack evaluator handling operator precedence and truncation toward zero.",
        ["3+2*2", "14-3/2"],
        [" 3 + 5 / 2 ", "100-20*3+5", "7/3", "0*5+9", "10-2*3-1", "42"],
    ))
    # 8. Semver sorting
    p.append(_make_problem(
        "python", "coding", "Python",
        "Semantic Version Sorter", "py_semver_sort", ["sorting", "parsing"], 4, 15,
        "Read semantic versions 'MAJOR.MINOR.PATCH' (one per line) and print them sorted ascending numerically.",
        "One version per line.",
        "Sorted versions, one per line.",
        "import sys\nvs=[l.strip() for l in sys.stdin if l.strip()]\nvs.sort(key=lambda v:tuple(map(int,v.split('.'))))\nprint('\\n'.join(vs))\n",
        "Parse into integer tuples so 1.10.0 > 1.2.0.",
        ["1.10.0\n1.2.0\n1.2.1", "2.0.0\n0.9.9\n1.0.0"],
        ["0.0.1\n0.0.0", "10.0.0\n2.9.9", "1.1.10\n1.1.2\n1.1.0", "3.0.1\n3.0.0", "1.2.3", "2.10.1\n2.2.9"],
    ))
    # 9. Config diff detector
    p.append(_make_problem(
        "python", "coding", "Python",
        "Environment Config Diff Generator", "py_config_diff", ["dicts", "diffing"], 4, 15,
        "Read two JSON objects (line 1 = old, line 2 = new). Print sorted diff lines: '+k=v', '-k', or '~k=old->new'.",
        "Two JSON object lines.",
        "Sorted diff lines (or NO_CHANGES).",
        "import sys,json\nlines=[l.strip() for l in sys.stdin if l.strip()]\na,b=json.loads(lines[0]),json.loads(lines[1])\nout=[]\nfor k in sorted(set(a)|set(b)):\n if k not in a: out.append(f'+{k}={b[k]}')\n elif k not in b: out.append(f'-{k}')\n elif a[k]!=b[k]: out.append(f'~{k}={a[k]}->{b[k]}')\nprint('\\n'.join(out) if out else 'NO_CHANGES')\n",
        "Iterate union of keys in sorted order and classify added/removed/changed.",
        ['{"a":1,"b":2}\n{"a":1,"b":3,"c":4}', '{"x":1}\n{"x":1}'],
        ['{}\n{"a":"hi"}', '{"a":1}\n{}', '{"b":2,"a":1}\n{"a":9,"c":3}', '{"k":0}\n{"k":1}', '{"p":"old"}\n{"p":"new"}', '{"a":1,"b":2}\n{"b":2,"a":1}'],
    ))
    # 10. CSV deduplicator keeping latest timestamp
    p.append(_make_problem(
        "python", "coding", "Python",
        "CSV Event Deduplicator By Latest Timestamp", "py_csv_dedupe", ["csv", "aggregation"], 4, 15,
        "Read CSV lines 'id,ts,status' (with header). Keep the latest row per id (tie-break: last seen), print sorted 'id,status'.",
        "CSV with header id,ts,status.",
        "Sorted id,status lines (no header).",
        "import sys,csv\nr=csv.DictReader(l for l in sys.stdin if l.strip())\nbest={}\nfor row in r:\n k=row['id']; t=int(row['ts'])\n if k not in best or t>=best[k][0]: best[k]=(t,row['status'])\nfor k in sorted(best): print(f'{k},{best[k][1]}')\n",
        "Track (ts, status) per id using >= so ties keep the latest seen row.",
        ["id,ts,status\nu1,10,open\nu1,20,closed\nu2,5,open", "id,ts,status\na,1,x\na,1,y"],
        ["id,ts,status\nb,5,ok\na,1,new", "id,ts,status\nx,9,a\nx,3,b", "id,ts,status\nk,1,one",
         "id,ts,status\nm,2,p\nn,3,q\nm,4,r", "id,ts,status\nz,10,old\nz,10,mid\nz,10,new", "id,ts,status\nu,0,init"],
    ))
    # 11. Bank transfer validator
    p.append(_make_problem(
        "python", "coding", "Python",
        "Ledger Transfer Batch Validator", "py_ledger_batch", ["state", "validation"], 4, 16,
        "Line 1: initial balances JSON. Remaining lines: 'SRC DST AMT'. Apply only if SRC has sufficient funds (AMT>0). Print final sorted 'ACC=BAL'.",
        "Line 1: JSON map of account->int. Remaining: SRC DST AMT.",
        "Sorted ACC=BAL lines.",
        "import sys,json\nlines=[l.strip() for l in sys.stdin if l.strip()]\nbal=json.loads(lines[0])\nfor l in lines[1:]:\n s,d,amt=l.split(); a=int(amt)\n if a>0 and bal.get(s,0)>=a and d in bal:\n  bal[s]-=a; bal[d]+=a\nfor k in sorted(bal): print(f'{k}={bal[k]}')\n",
        "Validate positive amount, destination existence, and sufficient source balance before mutating.",
        ['{"A":100,"B":50}\nA B 30\nB A 90', '{"X":10,"Y":0}\nX Y 10\nX Y 5'],
        ['{"A":50,"B":50}\nA B -10', '{"A":50,"B":50}\nA Z 10', '{"A":10,"B":20}\nA B 10\nB A 30',
         '{"A":0,"B":0}', '{"C":5,"A":5}\nC A 1\nA C 6', '{"A":100,"B":0}\nA B 50\nA B 50'],
    ))
    # 12. Weighted job scheduling / greedy non-overlapping count
    p.append(_make_problem(
        "python", "coding", "Python",
        "Maximize Non-Overlapping Bookings", "py_interval_schedule", ["greedy", "intervals"], 4, 15,
        "Each line is 'start,end'. Print the maximum number of non-overlapping bookings (end <= next start).",
        "Lines of start,end integers.",
        "Single integer count.",
        "import sys\nivs=[tuple(map(int,l.split(','))) for l in sys.stdin if l.strip()]\nivs.sort(key=lambda x:(x[1],x[0]))\ncnt=0; last=-10**18\nfor s,e in ivs:\n if s>=last: cnt+=1; last=e\nprint(cnt)\n",
        "Classic activity selection: sort by end time ascending and greedily pick compatible bookings.",
        ["1,3\n2,4\n3,5", "1,10\n2,3\n3,4\n4,5"],
        ["0,1\n1,2\n2,3", "1,5\n1,5\n1,5", "5,6\n1,2\n3,4", "1,2", "1,4\n2,3\n3,6\n5,7", "0,10\n1,2\n4,5"],
    ))
    return p


def _data_analyst_problems() -> list[dict]:
    p = []
    # 12 realistic DA problems using stdlib csv/math/statistics/collections (always available in sandbox)
    specs = [
        ("Dirty Currency Revenue Cleaner", "da_currency_clean", ["cleaning", "aggregation"],
         "Read CSV lines 'region,amount' where amount may contain '$', commas, spaces, or blanks. Sum valid amounts per region and print sorted 'region:total' (2 decimals).",
         "import sys,csv,re\nr=csv.DictReader(l for l in sys.stdin if l.strip())\ntot={}\nfor row in r:\n raw=(row['amount'] or '').replace('$','').replace(',','').strip()\n if not raw: continue\n try: val=float(raw)\n except ValueError: continue\n k=row['region'].strip().title()\n tot[k]=tot.get(k,0.0)+val\nfor k in sorted(tot): print(f'{k}:{tot[k]:.2f}')\n",
         ["region,amount\nnorth,$1,200.50\nNORTH, 99.50\nsouth,\nsouth,abc", "region,amount\neast,$50\nwest,$25.25"],
         ["region,amount\na,10\na,20", "region,amount\n x , $100 \nX,50", "region,amount\nN,0\nS,$0.00", "region,amount\nr1,$1,000\nr2,$2,000", "region,amount\nwest,12.345", "region,amount\nA,bad\nB,1.5"]),
        ("Order KPI Summary Report", "da_kpi_summary", ["kpis", "aggregation"],
         "Read CSV 'order_id,status,amount'. For completed orders print 'count=N', 'revenue=X.XX', 'aov=Y.YY'.",
         "import sys,csv\nr=csv.DictReader(l for l in sys.stdin if l.strip())\nvals=[float(row['amount']) for row in r if row['status'].strip().lower()=='completed']\ncnt=len(vals); rev=sum(vals); aov=rev/cnt if cnt else 0.0\nprint(f'count={cnt}')\nprint(f'revenue={rev:.2f}')\nprint(f'aov={aov:.2f}')\n",
         ["order_id,status,amount\n1,completed,100\n2,cancelled,500\n3,COMPLETED,200", "order_id,status,amount\n1,refunded,50"],
         ["order_id,status,amount\n1,completed,10.5", "order_id,status,amount\n1,completed,10\n2,completed,20\n3,completed,30", "order_id,status,amount\n1,open,99", "order_id,status,amount\n1,completed,0", "order_id,status,amount\n1,completed,99.99\n2,completed,0.01", "order_id,status,amount\n1,completed,7\n2,completed,8"]),
        ("Customer Churn Rate By Plan", "da_churn_rate", ["cohorts", "metrics"],
         "Read CSV 'plan,active' (active is 1 or 0). Print churn percentage (active==0 / total * 100, 2 decimals) sorted by plan as 'plan:pct'.",
         "import sys,csv\nfrom collections import defaultdict\nr=csv.DictReader(l for l in sys.stdin if l.strip())\ntot=defaultdict(int); ch=defaultdict(int)\nfor row in r:\n pl=row['plan'].strip()\n tot[pl]+=1\n if row['active'].strip()=='0': ch[pl]+=1\nfor pl in sorted(tot): print(f'{pl}:{(100.0*ch[pl]/tot[pl]):.2f}')\n",
         ["plan,active\nPro,1\nPro,0\nBasic,1\nBasic,1", "plan,active\nFree,0\nFree,0"],
         ["plan,active\nA,1", "plan,active\nA,0", "plan,active\nX,1\nX,0\nX,0", "plan,active\nB,1\nA,0", "plan,active\nP,1\nP,1\nP,0", "plan,active\nZ,0\nZ,1"]),
        ("Trimmed Mean Robust Metric", "da_trimmed_mean", ["statistics", "outliers"],
         "Read space-separated floats. Drop the single smallest and single largest value when n>=3, then print mean rounded to 2 decimals.",
         "import sys\nvals=sorted(map(float,sys.stdin.read().split()))\nif len(vals)>=3: vals=vals[1:-1]\nprint(f'{(sum(vals)/len(vals)):.2f}')\n",
         ["1 10 20 30 1000", "5 15"],
         ["10", "1 2 3", "100 10 10 10 0", "-10 0 10 20", "5 5 5 5", "2 4 6 8"]),
        ("Pivot Channel By Quarter", "da_pivot_quarter", ["pivot", "aggregation"],
         "Read CSV 'channel,quarter,rev'. Print sorted 'channel|Q1=X,Q2=Y' totals (integer rounding or 2 decimals).",
         "import sys,csv\nfrom collections import defaultdict\nr=csv.DictReader(l for l in sys.stdin if l.strip())\nd=defaultdict(lambda:{'Q1':0.0,'Q2':0.0})\nfor row in r:\n d[row['channel']][row['quarter']]+=float(row['rev'])\nfor ch in sorted(d): print(f\"{ch}|Q1={d[ch]['Q1']:.2f},Q2={d[ch]['Q2']:.2f}\")\n",
         ["channel,quarter,rev\nweb,Q1,10\nweb,Q2,20\napp,Q1,5", "channel,quarter,rev\nweb,Q1,100"],
         ["channel,quarter,rev\na,Q2,7.5", "channel,quarter,rev\nb,Q1,1\na,Q1,2\na,Q2,3", "channel,quarter,rev\nx,Q1,0", "channel,quarter,rev\nw,Q1,10\nw,Q1,15", "channel,quarter,rev\nc,Q2,50\nc,Q2,25", "channel,quarter,rev\nm,Q1,4\nm,Q2,6"]),
        ("Rolling 3-Day Sales Average", "da_rolling_avg", ["time_series", "window"],
         "Read comma-separated numbers. Output trailing 3-element average at each position rounded to 2 decimals, comma-separated.",
         "import sys\nvals=list(map(float,sys.stdin.read().strip().split(',')))\nout=[f'{sum(vals[max(0,i-2):i+1])/len(vals[max(0,i-2):i+1]):.2f}' for i in range(len(vals))]\nprint(','.join(out))\n",
         ["10,20,30,40", "5,15"],
         ["10", "0,0,0", "1,2,3,4,5", "10,0,20,30", "100,200,300", "3,6,9,12"]),
        ("Median Absolute Deviation Outliers", "da_iqr_outliers", ["statistics", "outliers"],
         "Read space-separated numbers. Compute Q1 (median of lower half) and Q3 (median of upper half), print count of values < Q1 - 1.5*IQR or > Q3 + 1.5*IQR.",
         "import sys,statistics\nv=sorted(map(float,sys.stdin.read().split()))\nn=len(v); m=n//2\nlo=v[:m]; hi=v[m:] if n%2==0 else v[m+1:]\nq1=statistics.median(lo); q3=statistics.median(hi); iqr=q3-q1\nprint(sum(1 for x in v if x<q1-1.5*iqr or x>q3+1.5*iqr))\n",
         ["10 11 12 13 14 15 100", "1 2 3 4 5 6"],
         ["-100 10 11 12 13 14", "5 5 5 5", "1 2 3 4 5 6 7 50", "10 12 14 16", "0 0 0 0 100", "2 3 4 5 6 7"]),
        ("Missing Value Column Report", "da_null_report", ["data_quality", "cleaning"],
         "Read CSV with header. Print 'col:missing_count' for every column in header order (empty or 'NA' or 'NULL' counts as missing).",
         "import sys,csv\nlines=[l for l in sys.stdin if l.strip()]\nr=csv.DictReader(lines)\nmiss={c:0 for c in r.fieldnames}\nfor row in r:\n for c in r.fieldnames:\n  if (row[c] or '').strip().upper() in ('','NA','NULL'): miss[c]+=1\nfor c in r.fieldnames: print(f'{c}:{miss[c]}')\n",
         ["a,b,c\n1,NA,3\n,2,null", "x,y\n1,2\n3,4"],
         ["a,b\nNA,NA", "k,v\n1,\n2,na", "c1,c2\nhello,world", "a,b\nNULL,1\n2,NULL", "x\n\n\n1", "p,q\n1,2\n,NA"]),
        ("Funnel Conversion Step Rates", "da_funnel_rates", ["funnels", "kpis"],
         "Read CSV 'stage,users' in funnel order. Print 'stage:pct' conversion vs previous stage (first stage is 100.00).",
         "import sys,csv\nr=list(csv.DictReader(l for l in sys.stdin if l.strip()))\nprev=None\nfor row in r:\n u=float(row['users'])\n pct=100.0 if prev is None else (100.0*u/prev if prev else 0.0)\n print(f\"{row['stage']}:{pct:.2f}\")\n prev=u\n",
         ["stage,users\nvisit,1000\nsignup,250\nbuy,50", "stage,users\na,100\nb,50"],
         ["stage,users\nx,0\ny,0", "stage,users\nvisit,500", "stage,users\ns1,200\ns2,100\ns3,25", "stage,users\na,10\nb,10", "stage,users\na,40\nb,10\nc,5", "stage,users\nstart,80\nend,20"]),
        ("Top Product Per Category", "da_top_product", ["ranking", "aggregation"],
         "Read CSV 'category,product,sales'. Print sorted 'category:product' for highest sales (tie-break: lexicographically smaller product).",
         "import sys,csv\nr=csv.DictReader(l for l in sys.stdin if l.strip())\nbest={}\nfor row in r:\n c,pr,s=row['category'],row['product'],float(row['sales'])\n if c not in best or s>best[c][0] or (s==best[c][0] and pr<best[c][1]): best[c]=(s,pr)\nfor c in sorted(best): print(f'{c}:{best[c][1]}')\n",
         ["category,product,sales\nTech,Phone,500\nTech,Laptop,800\nHome,Lamp,100", "category,product,sales\nA,z,10\nA,a,10"],
         ["category,product,sales\nX,p,1", "category,product,sales\nB,b,20\nA,a,30", "category,product,sales\nC,m,5\nC,n,9", "category,product,sales\nT,x,0\nT,y,0", "category,product,sales\nK,p1,100\nK,p2,99", "category,product,sales\nZ,item,42"]),
        ("Weighted Average Score Calculator", "da_weighted_avg", ["metrics", "math"],
         "Read CSV 'value,weight'. Print weighted average rounded to 2 decimals (0.00 if total weight is 0).",
         "import sys,csv\nr=csv.DictReader(l for l in sys.stdin if l.strip())\nnum=0.0; den=0.0\nfor row in r:\n v,w=float(row['value']),float(row['weight'])\n num+=v*w; den+=w\nprint(f'{(num/den if den else 0.0):.2f}')\n",
         ["value,weight\n80,0.4\n90,0.6", "value,weight\n10,0"],
         ["value,weight\n100,1", "value,weight\n50,2\n100,2", "value,weight\n0,5\n10,5", "value,weight\n70,1\n80,3", "value,weight\n20,0.2\n40,0.8", "value,weight\n5,10"]),
        ("Email Domain Frequency Table", "da_domain_freq", ["text", "aggregation"],
         "Read one email per line (ignore blanks/invalid without '@'). Print top counts 'domain:count' sorted by (-count, domain).",
         "import sys\nfrom collections import Counter\nc=Counter()\nfor l in sys.stdin:\n s=l.strip().lower()\n if '@' in s: c[s.split('@',1)[1]]+=1\nfor d,n in sorted(c.items(), key=lambda x:(-x[1],x[0])): print(f'{d}:{n}')\n",
         ["a@gmail.com\nB@GMAIL.COM\nc@yahoo.com", "x@co.io\ny@ab.io"],
         ["invalid\na@b.com", "u@x.com\nv@x.com\nw@x.com", "a@a.com", "1@b.com\n2@a.com", "p@q.org\nr@q.org\ns@z.org", "m@n.net"]),
    ]
    for title, tag, tags, stmt, ref, samps, hids in specs:
        p.append(_make_problem("data_analyst", "data_analysis", "Pandas and Data Cleaning", title, tag, tags, 4, 16, stmt, "Structured CSV/text on stdin.", "Deterministic stdout.", ref, "Use stdlib csv/collections/statistics cleanly with edge-case guards.", samps, hids))
    return p


def _ai_ds_problems() -> list[dict]:
    p = []
    specs = [
        ("Binary Classification Metrics From Scratch", "ai_clf_metrics", ["metrics", "classification"],
         "Line 1: comma-separated y_true (0/1). Line 2: y_pred (0/1). Print precision, recall, f1 (2 decimals each, 0.00 when denom 0).",
         "import sys\na,b=[list(map(int,l.split(','))) for l in sys.stdin if l.strip()]\ntp=sum(1 for x,y in zip(a,b) if x==1 and y==1)\nfp=sum(1 for x,y in zip(a,b) if x==0 and y==1)\nfn=sum(1 for x,y in zip(a,b) if x==1 and y==0)\npr=tp/(tp+fp) if (tp+fp) else 0.0\nrc=tp/(tp+fn) if (tp+fn) else 0.0\nf1=2*pr*rc/(pr+rc) if (pr+rc) else 0.0\nprint(f'precision={pr:.2f}')\nprint(f'recall={rc:.2f}')\nprint(f'f1={f1:.2f}')\n",
         ["1,1,0,0\n1,0,1,0", "0,0\n0,0"],
         ["1,1\n1,1", "1,0\n0,1", "1,1,1,0\n1,1,0,0", "0,0,1\n1,1,1", "1,0,1,0\n1,0,1,0", "0,1,0\n0,0,0"]),
        ("Cosine Similarity Top-K Retriever", "ai_cosine_topk", ["retrieval", "embeddings"],
         "Line 1: K. Line 2: query vector (comma floats). Remaining: 'id:v1,v2,...'. Print top K ids sorted by (-cos, id).",
         "import sys,math\nlines=[l.strip() for l in sys.stdin if l.strip()]\nk=int(lines[0]); q=list(map(float,lines[1].split(',')))\ndef cos(a,b):\n na=math.sqrt(sum(x*x for x in a)); nb=math.sqrt(sum(y*y for y in b))\n return sum(x*y for x,y in zip(a,b))/(na*nb) if na and nb else 0.0\nscores=[]\nfor l in lines[2:]:\n did,vec=l.split(':'); v=list(map(float,vec.split(',')))\n scores.append((cos(q,v),did))\nfor sc,did in sorted(scores, key=lambda x:(-round(x[0],9),x[1]))[:k]: print(did)\n",
         ["2\n1,0\nd1:1,0\nd2:0,1\nd3:1,1", "1\n0,1\na:0,2\nb:1,0"],
         ["1\n1,1\nx:1,1\ny:-1,-1", "2\n0,0\na:1,0\nb:0,1", "1\n1,2\nd1:2,4\nd2:1,0", "3\n1,0\na:1,0\nb:1,0", "2\n1,-1\na:1,1\nb:2,-2\nc:0,1", "1\n3,4\na:6,8"]),
        ("Overlapping Document Chunker", "ai_doc_chunker", ["rag", "chunking"],
         "Line 1: chunk_size overlap. Line 2: whitespace-separated tokens. Print chunks joined by single spaces, one per line.",
         "import sys\nlines=[l.strip() for l in sys.stdin if l.strip()]\ncs,ov=map(int,lines[0].split()); toks=lines[1].split()\nstep=max(1,cs-ov); i=0\nwhile i<len(toks):\n print(' '.join(toks[i:i+cs]))\n if i+cs>=len(toks): break\n i+=step\n",
         ["3 1\na b c d e", "2 0\nx y z"],
         ["4 2\n1 2 3 4 5 6", "5 1\na b", "2 1\na b c", "3 0\na b c d e f", "1 0\na b", "3 2\na b c d"]),
        ("Min-Max Feature Scaler", "ai_minmax_scaler", ["preprocessing", "scaling"],
         "Read space-separated floats. Scale to [0,1] (all 0.00 if constant). Print rounded to 2 decimals, space-separated.",
         "import sys\nv=list(map(float,sys.stdin.read().split()))\nlo,hi=min(v),max(v); d=hi-lo\nprint(' '.join(f'{((x-lo)/d if d else 0.0):.2f}' for x in v))\n",
         ["10 20 30", "5 5 5"],
         ["0 10", "-10 0 10", "1 2 3 4 5", "7", "2 4 6", "100 50 0"]),
        ("Softmax Probability Distribution", "ai_softmax", ["deep_learning", "numerical"],
         "Read space-separated logits. Apply numerically stable softmax (subtract max) and print probabilities to 4 decimals.",
         "import sys,math\nz=list(map(float,sys.stdin.read().split()))\nm=max(z); e=[math.exp(x-m) for x in z]; s=sum(e)\nprint(' '.join(f'{x/s:.4f}' for x in e))\n",
         ["0 0", "1 2 3"],
         ["1000 1000", "0", "-1 0 1", "5 0", "2 2 2", "10 11"]),
        ("K-Nearest Neighbors Majority Vote", "ai_knn_vote", ["knn", "classification"],
         "Line 1: K. Line 2: query x,y. Remaining: 'x,y,label'. Print majority label among K nearest Euclidean points (tie-break: smaller label).",
         "import sys,math\nfrom collections import Counter\nlines=[l.strip() for l in sys.stdin if l.strip()]\nk=int(lines[0]); qx,qy=map(float,lines[1].split(','))\npts=[]\nfor l in lines[2:]:\n x,y,lb=l.split(','); pts.append((math.hypot(float(x)-qx,float(y)-qy),lb))\npts.sort(key=lambda t:(t[0],t[1]))\nc=Counter(lb for _,lb in pts[:k])\nprint(sorted(c.items(), key=lambda x:(-x[1],x[0]))[0][0])\n",
         ["3\n0,0\n1,0,A\n0,1,A\n5,5,B", "1\n10,10\n0,0,A\n9,9,B"],
         ["2\n0,0\n1,0,B\n1,0,A", "3\n2,2\n2,2,X\n2,3,Y\n2,1,Y", "1\n0,0\n1,1,Z", "3\n5,5\n4,5,C\n5,4,C\n0,0,D", "2\n0,0\n1,0,pos\n2,0,pos", "3\n1,1\n0,0,a\n2,2,b\n1,2,a"]),
        ("Z-Score Standardization", "ai_zscore", ["preprocessing", "statistics"],
         "Read space-separated floats. Standardize with population std (0.00 if std==0). Print rounded to 2 decimals.",
         "import sys,math\nv=list(map(float,sys.stdin.read().split()))\nmu=sum(v)/len(v); std=math.sqrt(sum((x-mu)**2 for x in v)/len(v))\nprint(' '.join(f'{((x-mu)/std if std else 0.0):.2f}' for x in v))\n",
         ["1 2 3", "4 4 4"],
         ["0 10", "-5 5", "10 20 30 40", "7", "2 2 4 4", "1 3 5 7"]),
        ("ROC-AUC Exact Pairwise Calculation", "ai_roc_auc", ["metrics", "ranking"],
         "Line 1: comma y_true (0/1). Line 2: comma y_score floats. Compute exact pairwise ROC-AUC (ties count 0.5), 4 decimals.",
         "import sys\nlines=[l.strip() for l in sys.stdin if l.strip()]\nyt=list(map(int,lines[0].split(','))); ys=list(map(float,lines[1].split(',')))\npos=[s for y,s in zip(yt,ys) if y==1]; neg=[s for y,s in zip(yt,ys) if y==0]\ntot=len(pos)*len(neg)\nw=sum(1.0 if p>n else (0.5 if p==n else 0.0) for p in pos for n in neg)\nprint(f'{(w/tot if tot else 0.0):.4f}')\n",
         ["1,0,1,0\n0.9,0.1,0.8,0.2", "1,0\n0.5,0.5"],
         ["1,0\n0.1,0.9", "1,1,0\n0.7,0.3,0.5", "1,0,0\n0.8,0.8,0.2", "0,1,0,1\n0.2,0.4,0.6,0.8", "1,1\n0.1,0.9", "1,0,1\n0.9,0.5,0.6"]),
        ("Confusion Matrix Counts", "ai_confusion_matrix", ["metrics", "classification"],
         "Line 1: comma y_true (0/1). Line 2: comma y_pred (0/1). Print 'TP=a FP=b FN=c TN=d'.",
         "import sys\na,b=[list(map(int,l.split(','))) for l in sys.stdin if l.strip()]\ntp=sum(1 for x,y in zip(a,b) if x==1 and y==1)\nfp=sum(1 for x,y in zip(a,b) if x==0 and y==1)\nfn=sum(1 for x,y in zip(a,b) if x==1 and y==0)\ntn=sum(1 for x,y in zip(a,b) if x==0 and y==0)\nprint(f'TP={tp} FP={fp} FN={fn} TN={tn}')\n",
         ["1,0,1,0\n1,1,0,0", "1,1\n1,1"],
         ["0,0\n0,0", "1,0\n0,1", "1,1,0,0\n0,0,1,1", "1,0,1\n1,0,1", "0,1,0,1\n0,1,1,1", "1\n0"]),
        ("TF Term Frequency Vectorizer", "ai_tf_vector", ["nlp", "tfidf"],
         "Read text lines. Print sorted 'token:count' over lowercased alphanumeric tokens.",
         "import sys,re\nfrom collections import Counter\ntoks=re.findall(r'[a-z0-9]+', sys.stdin.read().lower())\nc=Counter(toks)\nfor k in sorted(c): print(f'{k}:{c[k]}')\n",
         ["Hello world, hello!", "AI & ML 101"],
         ["a b a c", "One two one", "Test!", "x_y x y", "foo BAR bar", "data"]),
        ("Exponential Moving Average", "ai_ema", ["time_series", "optimization"],
         "Line 1: alpha. Line 2: comma floats. Output EMA values rounded to 2 decimals, comma-separated (ema[0]=x[0]).",
         "import sys\nlines=[l.strip() for l in sys.stdin if l.strip()]\na=float(lines[0]); xs=list(map(float,lines[1].split(',')))\nema=xs[0]; out=[f'{ema:.2f}']\nfor x in xs[1:]: ema=a*x+(1-a)*ema; out.append(f'{ema:.2f}')\nprint(','.join(out))\n",
         ["0.5\n10,20,30", "1.0\n5,10,15"],
         ["0.0\n5,10,15", "0.2\n10,10,10", "0.5\n100", "0.3\n0,10,20,30", "0.8\n1,2,3", "0.5\n4,8,12,16"]),
        ("One-Hot Encoder With Fixed Vocabulary", "ai_onehot_encode", ["preprocessing", "encoding"],
         "Line 1: comma vocabulary. Remaining lines: category token. Print comma-separated 0/1 row (all 0 for unknown).",
         "import sys\nlines=[l.strip() for l in sys.stdin if l.strip()]\nvocab=lines[0].split(',')\nfor tok in lines[1:]:\n print(','.join('1' if v==tok else '0' for v in vocab))\n",
         ["cat,dog,bird\ndog\nfish", "a,b\na\nb"],
         ["x,y,z\nz", "r,g,b\nblue", "a\na\na", "1,2,3\n2\n3\n1", "p,q\nunknown", "k,m\nk\nk\nm"]),
    ]
    for title, tag, tags, stmt, ref, samps, hids in specs:
        p.append(_make_problem("ai_data_science", "ml_ai", "Python", title, tag, tags, 4, 16, stmt, "Deterministic stdin.", "Deterministic stdout.", ref, "Implement cleanly from scratch without external network or randomness.", samps, hids))
    return p


def main() -> int:
    banks = {
        "data/seed_track_code_python.json": _python_problems(),
        "data/seed_track_code_data_analyst.json": _data_analyst_problems(),
        "data/seed_track_code_ai_data_science.json": _ai_ds_problems(),
    }
    for rel, probs in banks.items():
        path = _ROOT / rel
        path.write_text(json.dumps(probs, indent=2), encoding="utf-8")
        print(f"Wrote {len(probs)} verified problems to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
