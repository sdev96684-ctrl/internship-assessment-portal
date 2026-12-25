"""Build and verify all 12 real C# coding problems inside the Docker .NET 8 sandbox."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from app.services.sandbox import DockerSandboxRunner


def _norm(s: str) -> str:
    return "\n".join(line.rstrip() for line in (s or "").replace("\r\n", "\n").strip().split("\n"))


def _specs() -> list[dict]:
    return [
        {
            "title": "LINQ Transaction Summary",
            "concept_tag": "dn_linq_txn_agg",
            "concept_tags": ["linq", "aggregation"],
            "statement": "Read CSV lines 'account,amount'. Using LINQ, group by account, sum amounts, and print sorted 'account:total' (2 decimals, InvariantCulture).",
            "code": """using System;
using System.Globalization;
using System.Linq;
using System.Collections.Generic;
var lines = new List<string>();
string? l;
while ((l = Console.ReadLine()) != null) if (!string.IsNullOrWhiteSpace(l)) lines.Add(l.Trim());
var groups = lines.Skip(1)
    .Select(x => x.Split(','))
    .GroupBy(p => p[0].Trim())
    .OrderBy(g => g.Key, StringComparer.Ordinal)
    .Select(g => $"{g.Key}:{g.Sum(p => decimal.Parse(p[1], CultureInfo.InvariantCulture)).ToString("F2", CultureInfo.InvariantCulture)}");
Console.WriteLine(string.Join("\\n", groups));
""",
            "samples": ["account,amount\nA,10.50\nB,5.00\nA,4.50", "account,amount\nZ,100\nM,25.25"],
            "hiddens": ["account,amount\nA,0", "account,amount\nB,1.25\nB,2.75\nA,10", "account,amount\nX,3.33\nX,6.67", "account,amount\nc,1\nb,2\na,3", "account,amount\nU,99.99\nU,0.01", "account,amount\nK,50\nK,-10"],
        },
        {
            "title": "Async Batch Fan-Out Simulation",
            "concept_tag": "dn_async_whenall",
            "concept_tags": ["async", "tasks"],
            "statement": "Line 1: timeout_ms. Line 2: comma-separated job durations (ms). Using Task.WhenAll and CancellationTokenSource, print DONE if all finish within timeout, else TIMEOUT.",
            "code": """using System;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
var timeout = int.Parse((Console.ReadLine() ?? "0").Trim());
var durations = (Console.ReadLine() ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries).Select(s => int.Parse(s.Trim())).ToArray();
using var cts = new CancellationTokenSource(timeout);
var tasks = durations.Select(d => Task.Delay(d, cts.Token)).ToArray();
try {
    await Task.WhenAll(tasks);
    Console.WriteLine("DONE");
} catch (OperationCanceledException) {
    Console.WriteLine("TIMEOUT");
}
""",
            "samples": ["200\n10,20,30", "30\n500,600"],
            "hiddens": ["250\n5,5", "20\n400", "300\n10,15", "25\n350,450", "200\n0,10", "15\n300,10"],
        },
        {
            "title": "Generic Cache With Expiry",
            "concept_tag": "dn_ttl_cache",
            "concept_tags": ["generics", "caching"],
            "statement": "Process commands 'PUT k v ttl' (valid while ts < ttl) and 'GET k ts' using a generic Cache<TKey,TValue>. Print value or MISS for each GET.",
            "code": """using System;
using System.Collections.Generic;
class Cache<TKey, TValue> where TKey : notnull {
    private readonly Dictionary<TKey, (TValue val, long ttl)> _map = new();
    public void Put(TKey k, TValue v, long ttl) => _map[k] = (v, ttl);
    public bool TryGet(TKey k, long ts, out TValue? val) {
        if (_map.TryGetValue(k, out var e) && ts < e.ttl) { val = e.val; return true; }
        val = default; return false;
    }
}
class Program {
    static void Main() {
        var c = new Cache<string, string>();
        string? l;
        while ((l = Console.ReadLine()) != null) {
            if (string.IsNullOrWhiteSpace(l)) continue;
            var p = l.Trim().Split(' ', StringSplitOptions.RemoveEmptyEntries);
            if (p[0] == "PUT") c.Put(p[1], p[2], long.Parse(p[3]));
            else if (p[0] == "GET") Console.WriteLine(c.TryGet(p[1], long.Parse(p[2]), out var v) ? v : "MISS");
        }
    }
}
""",
            "samples": ["PUT a 10 100\nGET a 50\nGET a 100", "GET x 0\nPUT x ok 10\nGET x 9"],
            "hiddens": ["PUT k v1 5\nPUT k v2 20\nGET k 10", "PUT a 1 10\nGET b 1", "PUT m hi 1\nGET m 0\nGET m 1", "PUT z 42 50\nGET z 49\nGET z 51", "PUT a 7 100\nPUT b 8 5\nGET b 6\nGET a 6", "PUT k 99 1000\nGET k 999"],
        },
        {
            "title": "Event-Driven Alert Pipeline",
            "concept_tag": "dn_events_pipeline",
            "concept_tags": ["delegates", "events"],
            "statement": "Line 1: threshold integer. Remaining lines: sensor readings. Raise a C# event whenever reading > threshold and print 'ALERT:<value>'.",
            "code": """using System;
class Monitor {
    public event Action<int>? ThresholdExceeded;
    private readonly int _limit;
    public Monitor(int limit) { _limit = limit; }
    public void Push(int v) { if (v > _limit) ThresholdExceeded?.Invoke(v); }
}
class Program {
    static void Main() {
        var limit = int.Parse((Console.ReadLine() ?? "0").Trim());
        var mon = new Monitor(limit);
        mon.ThresholdExceeded += v => Console.WriteLine($"ALERT:{v}");
        string? l;
        while ((l = Console.ReadLine()) != null) {
            if (string.IsNullOrWhiteSpace(l)) continue;
            mon.Push(int.Parse(l.Trim()));
        }
    }
}
""",
            "samples": ["10\n5\n12\n10\n20", "0\n-1\n1"],
            "hiddens": ["5\n6\n7", "100\n101", "50\n10\n55\n49\n60", "3\n4", "-5\n-10\n-4", "1\n0\n2\n3"],
        },
        {
            "title": "Repository With Constructor DI",
            "concept_tag": "dn_repo_di",
            "concept_tags": ["di", "patterns"],
            "statement": "Implement IUserRepository and InMemoryUserRepository injected into UserService. Commands: 'ADD id name' or 'GET id' (print name or NOT_FOUND).",
            "code": """using System;
using System.Collections.Generic;
interface IUserRepository { void Add(string id, string name); string? Get(string id); }
class InMemoryUserRepository : IUserRepository {
    private readonly Dictionary<string, string> _d = new();
    public void Add(string id, string name) => _d[id] = name;
    public string? Get(string id) => _d.TryGetValue(id, out var n) ? n : null;
}
class UserService {
    private readonly IUserRepository _repo;
    public UserService(IUserRepository repo) { _repo = repo; }
    public void Add(string id, string name) => _repo.Add(id, name);
    public string Lookup(string id) => _repo.Get(id) ?? "NOT_FOUND";
}
class Program {
    static void Main() {
        var svc = new UserService(new InMemoryUserRepository());
        string? l;
        while ((l = Console.ReadLine()) != null) {
            if (string.IsNullOrWhiteSpace(l)) continue;
            var p = l.Trim().Split(' ', 3, StringSplitOptions.RemoveEmptyEntries);
            if (p[0] == "ADD") svc.Add(p[1], p[2]);
            else if (p[0] == "GET") Console.WriteLine(svc.Lookup(p[1]));
        }
    }
}
""",
            "samples": ["ADD 1 Alice\nGET 1\nGET 2", "GET 9\nADD 9 Bob\nGET 9"],
            "hiddens": ["ADD 1 A\nADD 1 B\nGET 1", "ADD x Jane\nGET x", "GET missing", "ADD 10 Leo\nADD 20 Mia\nGET 20\nGET 10", "ADD 7 Z\nGET 8\nGET 7", "ADD a One\nGET b\nGET a"],
        },
        {
            "title": "Custom Domain Exception Handler",
            "concept_tag": "dn_custom_exception",
            "concept_tags": ["exceptions", "validation"],
            "statement": "Line 1: initial balance. Remaining lines: 'DEBIT amt' or 'CREDIT amt'. Throw custom InsufficientFundsException on overdraft and print 'ERR:INSUFFICIENT'; otherwise print updated balance.",
            "code": """using System;
class InsufficientFundsException : Exception { public InsufficientFundsException(string m) : base(m) {} }
class Account {
    public int Balance { get; private set; }
    public Account(int b) { Balance = b; }
    public void Credit(int a) => Balance += a;
    public void Debit(int a) { if (a > Balance) throw new InsufficientFundsException("low"); Balance -= a; }
}
class Program {
    static void Main() {
        var acct = new Account(int.Parse((Console.ReadLine() ?? "0").Trim()));
        string? l;
        while ((l = Console.ReadLine()) != null) {
            if (string.IsNullOrWhiteSpace(l)) continue;
            var p = l.Trim().Split(' ');
            var amt = int.Parse(p[1]);
            try {
                if (p[0] == "CREDIT") acct.Credit(amt); else acct.Debit(amt);
                Console.WriteLine(acct.Balance);
            } catch (InsufficientFundsException) {
                Console.WriteLine("ERR:INSUFFICIENT");
            }
        }
    }
}
""",
            "samples": ["100\nDEBIT 40\nDEBIT 80", "0\nCREDIT 50\nDEBIT 50"],
            "hiddens": ["10\nDEBIT 11", "50\nDEBIT 20\nCREDIT 5\nDEBIT 35", "0\nDEBIT 1", "100\nCREDIT 100\nDEBIT 150", "25\nDEBIT 25\nDEBIT 1", "5\nCREDIT 10\nDEBIT 7"],
        },
        {
            "title": "Order Discount Strategy Pattern",
            "concept_tag": "dn_strategy_pattern",
            "concept_tags": ["patterns", "oop"],
            "statement": "Read lines 'TYPE AMOUNT VALUE' where TYPE is PCT (percent off) or FLAT (fixed off, min 0). Use IDiscountStrategy and print final amount to 2 decimals (InvariantCulture).",
            "code": """using System;
using System.Globalization;
interface IDiscountStrategy { decimal Apply(decimal amount, decimal value); }
class PctDiscount : IDiscountStrategy { public decimal Apply(decimal a, decimal v) => Math.Max(0m, a * (1m - v / 100m)); }
class FlatDiscount : IDiscountStrategy { public decimal Apply(decimal a, decimal v) => Math.Max(0m, a - v); }
class Program {
    static void Main() {
        string? l;
        while ((l = Console.ReadLine()) != null) {
            if (string.IsNullOrWhiteSpace(l)) continue;
            var p = l.Trim().Split(' ');
            IDiscountStrategy s = p[0] == "PCT" ? new PctDiscount() : new FlatDiscount();
            var res = s.Apply(decimal.Parse(p[1], CultureInfo.InvariantCulture), decimal.Parse(p[2], CultureInfo.InvariantCulture));
            Console.WriteLine(res.ToString("F2", CultureInfo.InvariantCulture));
        }
    }
}
""",
            "samples": ["PCT 100 20\nFLAT 50 15", "FLAT 10 25"],
            "hiddens": ["PCT 200 50", "PCT 100 0", "FLAT 100 100", "PCT 80 12.5", "FLAT 42.50 2.50", "PCT 50 110"],
        },
        {
            "title": "Log Severity Filter With Deferred IEnumerable",
            "concept_tag": "dn_deferred_linq",
            "concept_tags": ["linq", "parsing"],
            "statement": "Line 1: service filter. Remaining lines: 'LEVEL SERVICE MSG'. Using a yield-return iterator, print only WARN or ERROR lines matching the service.",
            "code": """using System;
using System.Collections.Generic;
static IEnumerable<string> Filter(IEnumerable<string> lines, string svc) {
    foreach (var l in lines) {
        var p = l.Split(' ', 3);
        if (p.Length >= 3 && (p[0] == "WARN" || p[0] == "ERROR") && p[1] == svc) yield return l;
    }
}
var svc = (Console.ReadLine() ?? "").Trim();
var all = new List<string>();
string? line;
while ((line = Console.ReadLine()) != null) if (!string.IsNullOrWhiteSpace(line)) all.Add(line.Trim());
foreach (var r in Filter(all, svc)) Console.WriteLine(r);
""",
            "samples": ["api\nINFO api ok\nERROR api boom\nWARN db slow\nWARN api retry", "auth\nERROR auth bad_token"],
            "hiddens": ["db\nERROR db timeout", "svc\nWARN svc high_mem\nINFO svc ok", "web\nERROR web 500", "a\nWARN a m1\nERROR a m2", "x\nERROR x fail", "q\nWARN q lag"],
        },
        {
            "title": "Bracket Balance Validator Using Stack<char>",
            "concept_tag": "dn_stack_validator",
            "concept_tags": ["collections", "stack"],
            "statement": "Read one line containing (), [], {} brackets (and optional other chars). Print VALID if properly balanced and nested, else INVALID.",
            "code": """using System;
using System.Collections.Generic;
var s = Console.ReadLine() ?? "";
var st = new Stack<char>();
var match = new Dictionary<char, char> { {')','('}, {']','['}, {'}','{'} };
bool ok = true;
foreach (var ch in s) {
    if (ch is '(' or '[' or '{') st.Push(ch);
    else if (match.TryGetValue(ch, out var open)) {
        if (st.Count == 0 || st.Pop() != open) { ok = false; break; }
    }
}
Console.WriteLine(ok && st.Count == 0 ? "VALID" : "INVALID");
""",
            "samples": ["({[]})", "([)]"],
            "hiddens": ["((()))", "(((", ")))", "a+(b*[c-d])", "{[()]}[]", "{[(])}"],
        },
        {
            "title": "Deterministic Rate Limiter Service",
            "concept_tag": "dn_rate_limiter_cs",
            "concept_tags": ["systems", "collections"],
            "statement": "Line 1: 'limit window'. Remaining lines: 'user ts' in non-decreasing order. Allow if fewer than limit prior allowed requests have ts - prev < window. Print ALLOW or DENY.",
            "code": """using System;
using System.Collections.Generic;
var cfg = (Console.ReadLine() ?? "1 1").Trim().Split(' ');
int L = int.Parse(cfg[0]), W = int.Parse(cfg[1]);
var map = new Dictionary<string, Queue<long>>();
string? l;
while ((l = Console.ReadLine()) != null) {
    if (string.IsNullOrWhiteSpace(l)) continue;
    var p = l.Trim().Split(' ');
    var u = p[0]; var ts = long.Parse(p[1]);
    if (!map.TryGetValue(u, out var q)) { q = new Queue<long>(); map[u] = q; }
    while (q.Count > 0 && ts - q.Peek() >= W) q.Dequeue();
    if (q.Count < L) { q.Enqueue(ts); Console.WriteLine("ALLOW"); }
    else Console.WriteLine("DENY");
}
""",
            "samples": ["2 10\nu1 0\nu1 5\nu1 6\nu1 10", "1 5\na 1\nb 1\na 5\na 6"],
            "hiddens": ["2 5\nu 0\nu 0\nu 0", "1 10\nu 1\nu 10\nu 11", "3 4\nx 1\nx 2\nx 3\nx 4", "2 1\nu 1\nu 1\nu 1\nu 2", "1 100\na 1\nb 2", "2 6\nu 0\nu 5\nu 6\nu 10"],
        },
        {
            "title": "Duplicate Email Detector With HashSet<string>",
            "concept_tag": "dn_hashset_dedupe",
            "concept_tags": ["collections", "strings"],
            "statement": "Read one email per line. Using HashSet<string> with OrdinalIgnoreCase, print UNIQUE or DUPLICATE for each non-empty trimmed email.",
            "code": """using System;
using System.Collections.Generic;
var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
string? l;
while ((l = Console.ReadLine()) != null) {
    var e = l.Trim();
    if (e.Length == 0) continue;
    Console.WriteLine(seen.Add(e) ? "UNIQUE" : "DUPLICATE");
}
""",
            "samples": ["a@x.com\nA@X.COM\nb@x.com", "u@y.io\nu@y.io"],
            "hiddens": ["x@a.com", "a@b.com\nA@b.com\na@B.com", "p@q.com\nr@s.com", "1@x.com\n2@x.com\n1@X.com", "m@n.org\nm@n.org\nm@n.org", "z@z.com\n y@y.com \nz@z.com"],
        },
        {
            "title": "CSV Report Builder With StringBuilder",
            "concept_tag": "dn_stringbuilder_csv",
            "concept_tags": ["strings", "formatting"],
            "statement": "Read lines 'item qty price'. Using StringBuilder and InvariantCulture, output 'item,qty,total' (2 decimals) followed by 'GRAND_TOTAL,amount'.",
            "code": """using System;
using System.Globalization;
using System.Text;
var sb = new StringBuilder();
decimal grand = 0m;
string? l;
while ((l = Console.ReadLine()) != null) {
    if (string.IsNullOrWhiteSpace(l)) continue;
    var p = l.Trim().Split(' ');
    var qty = int.Parse(p[1]);
    var price = decimal.Parse(p[2], CultureInfo.InvariantCulture);
    var tot = qty * price;
    grand += tot;
    sb.AppendLine($"{p[0]},{qty},{tot.ToString("F2", CultureInfo.InvariantCulture)}");
}
sb.Append($"GRAND_TOTAL,{grand.ToString("F2", CultureInfo.InvariantCulture)}");
Console.WriteLine(sb.ToString());
""",
            "samples": ["Book 2 15.50\nPen 4 1.25", "Hat 1 20"],
            "hiddens": ["A 3 10", "X 0 99.99", "P 1 0.50\nQ 2 0.25", "Item 5 2.20", "M 10 1.00", "Z 2 3.33"],
        },
    ]


def main() -> int:
    runner = DockerSandboxRunner()
    out: list[dict] = []
    timings: list[float] = []

    for sp in _specs():
        samples = []
        for s_in in sp["samples"]:
            t0 = time.perf_counter()
            res = runner.run_csharp(sp["code"], s_in)
            timings.append(time.perf_counter() - t0)
            if res.status != "OK":
                raise RuntimeError(f"Sample failed on {sp['title']}: {res.status} {res.stderr}")
            samples.append({"input": s_in, "output": _norm(res.stdout)})

        hiddens = []
        for h_in in sp["hiddens"]:
            t0 = time.perf_counter()
            res = runner.run_csharp(sp["code"], h_in)
            timings.append(time.perf_counter() - t0)
            if res.status != "OK":
                raise RuntimeError(f"Hidden failed on {sp['title']}: {res.status} {res.stderr}")
            hiddens.append({"input": h_in, "output": _norm(res.stdout)})

        print(f"VERIFIED in Docker .NET 8: {sp['title']} ({len(samples)} sample, {len(hiddens)} hidden)")
        out.append({
            "track": "dotnet_developer",
            "category": "coding",
            "problem_type": "csharp",
            "slot": "track_code",
            "language": "csharp",
            "estimated_minutes": 18,
            "concept_tag": sp["concept_tag"],
            "concept_tags": sp["concept_tags"],
            "difficulty": "hard",
            "difficulty_level": 4,
            "primary_skill": "C# Fundamentals",
            "title": sp["title"],
            "statement": f"C# (.NET 8, write from scratch; no starter code). {sp['statement']}",
            "input_format": "Lines on standard input.",
            "output_format": "Deterministic lines on standard output.",
            "constraints": "Standard library only; offline .NET 8 sandbox (compile 20s, run 5s).",
            "starter_code": "",
            "reference_solution": sp["code"],
            "approach_notes": "Implement using idiomatic C# 8+ features, proper null handling, and InvariantCulture.",
            "sample_cases": samples,
            "hidden_cases": hiddens,
            "review_status": "approved",
        })

    out_path = _ROOT / "data" / "dotnet" / "coding.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    timings.sort()
    p95 = timings[int(0.95 * (len(timings) - 1))] if timings else 0.0
    print(f"\nDONE: Wrote {len(out)} Docker-verified C# problems to {out_path}")
    print(f"Runs: {len(timings)}, avg={sum(timings)/len(timings):.2f}s, p95={p95:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
