"""Build data/dotnet/{mcq,theory,coding}.json and reports/dotnet_question_review.csv."""

from __future__ import annotations

import csv
import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def _build_mcqs() -> list[dict]:
    items: list[dict] = []

    def add(topic: str, skill: str, fact: str, status: str, q: str, opts: list[str], correct: int, exp: str, diff: int = 2) -> None:
        assert len(opts) == 4 and len(set(opts)) == 4, f"Options must be 4 distinct strings: {q}"
        for o in opts:
            low = o.lower()
            assert "all of the above" not in low and "none of the above" not in low, f"Forbidden option in: {q}"
        items.append({
            "track": "dotnet_developer",
            "section_type": "technical_mcq",
            "topic": topic,
            "primary_skill": skill,
            "difficulty_level": diff,
            "source_type": "bank",
            "source_fact": fact,
            "review_status": status,
            "question_text": q,
            "options": opts,
            "correct_index": correct,
            "explanation": exp,
        })

    # 40 approved FACTS-derived MCQs (F01..F26 from different angles)
    approved_specs = [
        ("dn_fundamentals", "C# Fundamentals", "F01", "Where is a value-type field declared inside a C# class stored at runtime?",
         ["Inline inside the class instance on the managed heap", "In a separate unmanaged OS thread table", "Inside the static metadata assembly only", "As a boxed System.Object on the stack"], 0, "F01: value types are stored inline where declared; fields of classes live on the heap."),
        ("dn_fundamentals", "C# Fundamentals", "F01", "What happens when you assign one reference-type variable to another in C#?",
         ["Both variables refer to the same heap object", "The heap object is deep-copied automatically", "The original variable becomes null", "A compile error occurs unless ref is used"], 0, "F01: reference-type assignment copies the reference."),
        ("dn_fundamentals", "C# Fundamentals", "F02", "What exception is thrown when unboxing an object containing an int directly to a double?",
         ["InvalidCastException", "NullReferenceException", "ArgumentOutOfRangeException", "FormatException"], 0, "F02: unboxing to the wrong type throws InvalidCastException."),
        ("dn_fundamentals", "C# Fundamentals", "F02", "What does boxing do in C#?",
         ["Wraps a value type in a System.Object allocation on the heap", "Converts a string to a UTF-8 byte array", "Compiles C# code into native assembly", "Marks a class as immutable"], 0, "F02: boxing allocates an object wrapper on the heap."),
        ("dn_fundamentals", "C# Fundamentals", "F03", "Which access modifier restricts access to derived classes within the same assembly only?",
         ["private protected", "protected internal", "internal", "protected"], 0, "F03: private protected = derived AND same assembly."),
        ("dn_fundamentals", "C# Fundamentals", "F03", "Which access modifier allows access from any code in the same assembly OR derived classes in another assembly?",
         ["protected internal", "private protected", "private", "public"], 0, "F03: protected internal = derived OR same assembly."),
        ("dn_fundamentals", "C# Fundamentals", "F04", "Why is StringBuilder preferred over string concatenation inside a large loop?",
         ["StringBuilder mutates an internal buffer instead of allocating a new string each iteration", "StringBuilder stores text in unmanaged stack memory only", "string cannot hold more than 256 characters", "StringBuilder skips Unicode encoding validation"], 0, "F04: string is immutable; StringBuilder mutates its buffer."),
        ("dn_fundamentals", "C# Fundamentals", "F04", "What does calling s.ToUpper() on a C# string s do to s itself?",
         ["Leaves s unchanged and returns a new string", "Modifies s in place on the heap", "Converts s into a StringBuilder", "Clears s if it contains spaces"], 0, "F04: strings are immutable."),
        ("dn_fundamentals", "C# Fundamentals", "F05", "How does the == operator behave on two C# string instances with the same characters?",
         ["Compares their character values and returns true", "Compares only their memory addresses", "Throws InvalidOperationException", "Compares hash codes ignoring characters"], 0, "F05: == on string compares values."),
        ("dn_fundamentals", "C# Fundamentals", "F05", "By default on a custom class without overrides, what does == compare?",
         ["Reference identity", "Every public property value", "JSON serialized text", "Hash table bucket index"], 0, "F05: default reference equality compares identity."),
        ("dn_fundamentals", "C# Fundamentals", "F06", "What is a C# nullable reference type annotation like string??",
         ["A compile-time static analysis annotation indicating null is allowed", "A runtime struct wrapper similar to Nullable<T>", "A garbage collector flag disabling collection", "An automatic empty-string initializer"], 0, "F06: nullable reference types are compile-time annotations."),
        ("dn_fundamentals", "C# Fundamentals", "F06", "Which properties does Nullable<int> (int?) expose to inspect whether a value is present?",
         ["HasValue and Value", "IsSet and Data", "Exists and Inner", "Present and Raw"], 0, "F06: Nullable<T> exposes HasValue and Value."),
        ("dn_fundamentals", "C# Fundamentals", "F07", "Where can a non-const readonly field in C# be assigned?",
         ["At declaration or inside a constructor of the declaring type", "Inside any public instance method", "Only as a compile-time literal expression", "Inside a finally block only"], 0, "F07: readonly can be assigned at declaration or in a constructor."),
        ("dn_fundamentals", "C# Fundamentals", "F07", "Which statement accurately describes a const field in C#?",
         ["It is a compile-time constant implicitly treated as static", "It can be assigned inside an instance constructor", "Its value is computed at runtime from config files", "It allows mutable reference objects like List<int>"], 0, "F07: const is compile-time and implicitly static."),
        ("dn_fundamentals", "C# Fundamentals", "F08", "What rule applies to an out parameter inside a C# method?",
         ["It must be definitely assigned before the method returns", "It must be initialized by the caller before the call", "It cannot be written to inside the method", "It is passed by value copy only"], 0, "F08: out must be assigned before return."),
        ("dn_fundamentals", "C# Fundamentals", "F08", "What is the purpose of the in parameter modifier in C#?",
         ["Pass by read-only reference to avoid copying without allowing mutation", "Allow the method to reassign the caller variable", "Force heap allocation of a struct", "Require the caller to leave the variable uninitialized"], 0, "F08: in passes a read-only reference."),
        ("dn_oop", "OOP", "F09", "Which OOP pillar hides internal object state behind controlled public methods or properties?",
         ["Encapsulation", "Polymorphism", "Inheritance", "Compilation"], 0, "F09: encapsulation controls access to internal state."),
        ("dn_oop", "OOP", "F09", "Which OOP pillar lets callers interact with multiple concrete types through a shared base or interface?",
         ["Polymorphism", "Encapsulation", "Serialization", "Boxing"], 0, "F09: polymorphism enables uniform handling."),
        ("dn_oop", "OOP", "F10", "Which capability does an abstract class have that a C# 8+ interface still cannot declare?",
         ["Instance fields holding object state", "Default method implementations", "Method signatures", "Property declarations"], 0, "F10: interfaces cannot declare instance fields."),
        ("dn_oop", "OOP", "F10", "How many abstract base classes versus interfaces can a single C# class inherit/implement?",
         ["One base class and multiple interfaces", "Multiple base classes and one interface", "One base class and one interface", "Multiple base classes and multiple interfaces"], 0, "F10: single class inheritance, multiple interface implementation."),
        ("dn_oop", "OOP", "F11", "When is method overloading resolved in C#?",
         ["At compile time based on the parameter list", "At runtime based on the heap object type", "By the garbage collector during compaction", "Inside the JIT finalizer thread"], 0, "F11: overloading is compile-time."),
        ("dn_oop", "OOP", "F11", "Which keyword pair enables runtime polymorphic method overriding in C#?",
         ["virtual in base class and override in derived class", "static in base class and new in derived class", "const in base class and readonly in derived class", "sealed in base class and abstract in derived class"], 0, "F11: virtual/override enables runtime dispatch."),
        ("dn_oop", "OOP", "F12", "If Animal a = new Dog(); and Speak() is virtual on Animal and overridden on Dog, which Speak() runs?",
         ["Dog.Speak() at runtime", "Animal.Speak() at compile time", "Both execute sequentially", "A compile error occurs"], 0, "F12: runtime dispatch calls Dog.Speak()."),
        ("dn_oop", "OOP", "F13", "What does marking a C# class as sealed prevent?",
         ["Other classes from inheriting from it", "Instantiating the class with new", "Declaring public properties inside it", "Implementing any interface"], 0, "F13: sealed prevents inheritance."),
        ("dn_oop", "OOP", "F13", "What does sealed override on a method achieve?",
         ["Prevents further subclasses from overriding that method", "Makes the method accessible only inside the file", "Converts the method into a compile-time constant", "Allows multiple return values"], 0, "F13: sealed override stops further overriding."),
        ("dn_oop", "OOP", "F14", "Which C# mechanism uses late (runtime) binding?",
         ["Virtual method dispatch or reflection", "Calling a static utility method directly", "Resolving method overloads with literal args", "Reading a const field"], 0, "F14: late binding resolves at runtime."),
        ("dn_memory_gc", "Memory and Resources", "F20", "What does the managed heap store in .NET?",
         ["Reference-type objects reclaimed by the garbage collector", "CPU registers for arithmetic", "Compile-time preprocessor macros", "Only local integer loop counters"], 0, "F20: managed heap holds reference objects."),
        ("dn_memory_gc", "Memory and Resources", "F20", "Which memory region holds active method call frames in LIFO order?",
         ["The thread stack", "The large object heap", "The SQL buffer pool", "The GAC cache"], 0, "F20: call frames live on the stack."),
        ("dn_memory_gc", "Memory and Resources", "F25", "What does a C# using statement guarantee for an IDisposable resource?",
         ["Dispose() is called when leaving scope even if an exception occurs", "The object is promoted to Gen 2 immediately", "All exceptions inside the block are silently ignored", "The object is serialized to disk"], 0, "F25: using ensures Dispose() runs."),
        ("dn_async_delegates", "Async and Delegates", "F21", "How does an event restrict access compared to a plain public delegate field?",
         ["External callers can only subscribe (+=) or unsubscribe (-=), not invoke or overwrite it", "Events run on a dedicated OS kernel thread", "Events cannot accept lambda expressions", "Events bypass compile-time signature checks"], 0, "F21: event protects invoke/assignment."),
        ("dn_async_delegates", "Async and Delegates", "F21", "What is a C# delegate?",
         ["A type-safe reference to methods matching a specific signature", "A database transaction isolation level", "A compiler directive for unsafe pointers", "A readonly configuration dictionary"], 0, "F21: type-safe method reference."),
        ("dn_async_delegates", "Async and Delegates", "F22", "What is the primary benefit of async/await for I/O-bound work in ASP.NET Core?",
         ["Frees the request thread during I/O waits, improving scalability", "Makes CPU-bound math execute with fewer instructions", "Bypasses TLS encryption on HTTP calls", "Runs every line sequentially on one global lock"], 0, "F22: non-blocking I/O improves scalability."),
        ("dn_generics_exceptions", "C# Fundamentals", "F23", "Why does List<int> outperform the legacy non-generic ArrayList for integers?",
         ["Provides compile-time type safety and avoids boxing/unboxing", "Uses disk swap instead of RAM", "Disables bounds checking automatically", "Limits capacity to 16 elements"], 0, "F23: generics avoid boxing and add type safety."),
        ("dn_generics_exceptions", "C# Fundamentals", "F24", "When does a finally block execute in try-catch-finally?",
         ["After try/catch completes whether or not an exception was thrown", "Only when a catch block matches", "Only when no exception occurs", "Only for ArgumentNullException"], 0, "F24: finally runs for cleanup in both cases."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "F15", "Which JOIN keeps every row from the left table and fills unmatched right columns with NULL?",
         ["LEFT JOIN", "INNER JOIN", "CROSS JOIN", "SELF JOIN"], 0, "F15: LEFT JOIN preserves left rows."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "F16", "What is the key difference between WHERE and HAVING in SQL?",
         ["WHERE filters rows before GROUP BY; HAVING filters groups after GROUP BY", "HAVING executes before FROM", "WHERE supports COUNT(*) and SUM() directly", "They are interchangeable aliases"], 0, "F16: WHERE before grouping, HAVING after."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "F17", "What is the main goal of database normalization?",
         ["Reduce data redundancy and prevent update/insert/delete anomalies", "Duplicate every column across tables for storage", "Remove all primary keys", "Eliminate SQL JOIN operations"], 0, "F17: normalization minimizes redundancy and anomalies."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "F18", "What does a foreign key constraint enforce?",
         ["Referential integrity between child rows and parent primary/unique keys", "Automatic full-text search indexing", "Row encryption at rest", "Alphabetical sorting of SELECT results"], 0, "F18: FK enforces referential integrity."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "F19", "Why can ORDER BY salary DESC LIMIT 1 OFFSET 1 return the wrong second highest salary?",
         ["Duplicate top salaries cause OFFSET 1 to return the highest salary again", "SQLite forbids OFFSET with ORDER BY", "LIMIT 1 ignores DESC sorting", "NULL salaries always sort to position 1"], 0, "F19: DISTINCT or DENSE_RANK handles duplicates."),
        ("dn_patterns_solid", "Design Patterns", "F26", "Which pattern encapsulates interchangeable algorithms behind a common interface?",
         ["Strategy", "Singleton", "Adapter", "Memento"], 0, "F26: Strategy swaps algorithms."),
    ]
    for topic, skill, fact, q, opts, corr, exp in approved_specs:
        add(topic, skill, fact, "approved", q, opts, corr, exp)

    # 26 external pending-review MCQs covering EXT-01..EXT-08 (excluded until admin approval)
    external_specs = [
        ("dn_collections_linq", "Collections and LINQ", "external:EXT-01", "When does a LINQ query built with Where() and Select() actually execute?",
         ["When enumerated (e.g., foreach or ToList())", "Immediately on the Where() line", "During compilation", "Only inside a background Task"], 0, "EXT-01: LINQ uses deferred execution."),
        ("dn_collections_linq", "Collections and LINQ", "external:EXT-01", "Which LINQ operator forces immediate materialization into a list?",
         ["ToList()", "Where()", "Select()", "Skip()"], 0, "EXT-01: ToList() enumerates immediately."),
        ("dn_collections_linq", "Collections and LINQ", "external:EXT-01", "What does FirstOrDefault() return on an empty List<string>?",
         ["null", "Throws InvalidOperationException", "Empty string", "Zero"], 0, "EXT-01: default(string) is null."),
        ("dn_collections_linq", "Collections and LINQ", "external:EXT-02", "Which collection provides O(1) average uniqueness checking and set operations?",
         ["HashSet<T>", "List<T>", "Queue<T>", "Stack<T>"], 0, "EXT-02: HashSet<T> enforces unique elements."),
        ("dn_collections_linq", "Collections and LINQ", "external:EXT-02", "Which dictionary type is safe for concurrent multi-threaded reads and writes?",
         ["ConcurrentDictionary<TKey,TValue>", "Dictionary<TKey,TValue>", "SortedList<TKey,TValue>", "Hashtable"], 0, "EXT-02: ConcurrentDictionary is thread-safe."),
        ("dn_collections_linq", "Collections and LINQ", "external:EXT-02", "What is the average lookup complexity by key in Dictionary<TKey,TValue>?",
         ["O(1)", "O(log n)", "O(n)", "O(n^2)"], 0, "EXT-02: hash-based O(1) average lookup."),
        ("dn_memory_gc", "Memory and Resources", "external:EXT-03", "Which GC generation collects short-lived temporary objects most frequently?",
         ["Generation 0", "Generation 2", "Large Object Heap", "Pinned Heap"], 0, "EXT-03: Gen 0 collects short-lived objects."),
        ("dn_memory_gc", "Memory and Resources", "external:EXT-03", "What is the purpose of implementing IDisposable?",
         ["Deterministically release unmanaged resources when finished", "Prevent heap allocation", "Enable async/await syntax", "Force compile-time immutability"], 0, "EXT-03: deterministic cleanup."),
        ("dn_memory_gc", "Memory and Resources", "external:EXT-03", "Objects above ~85 KB in .NET are typically allocated in which area?",
         ["Large Object Heap (LOH)", "Thread stack", "Gen 0 ephemeral segment", "Register file"], 0, "EXT-03: LOH holds large objects."),
        ("dn_aspnet_api", "ASP.NET Core", "external:EXT-04", "Which DI lifetime creates one instance per HTTP request in ASP.NET Core?",
         ["Scoped", "Transient", "Singleton", "Static"], 0, "EXT-04: Scoped = once per HTTP request."),
        ("dn_aspnet_api", "ASP.NET Core", "external:EXT-04", "Why is injecting a Scoped DbContext directly into a Singleton service a bug (captive dependency)?",
         ["The DbContext lives too long and is not thread-safe across requests", "Singletons cannot take constructor parameters", "DbContext is always read-only in Singletons", "Transient services fail to compile"], 0, "EXT-04: captive dependency causes concurrency/disposal bugs."),
        ("dn_aspnet_api", "ASP.NET Core", "external:EXT-04", "Which DI lifetime returns a brand-new instance every time it is requested?",
         ["Transient", "Scoped", "Singleton", "Pooled"], 0, "EXT-04: Transient creates per injection."),
        ("dn_aspnet_api", "ASP.NET Core", "external:EXT-05", "In ASP.NET Core, why does middleware registration order in Program.cs matter?",
         ["Requests flow through middleware in the order registered (responses unwind in reverse)", "Only the first registered middleware executes", "Middleware runs in alphabetical order", "Order affects only logging formatting"], 0, "EXT-05: pipeline ordering matters."),
        ("dn_aspnet_api", "ASP.NET Core", "external:EXT-05", "Which status code is standard when a POST creates a new REST resource?",
         ["201 Created", "204 No Content", "302 Found", "409 Conflict"], 0, "EXT-05: 201 Created."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "external:EXT-06", "What does AsNoTracking() do on an EF Core read-only query?",
         ["Skips change-tracker snapshotting to lower memory and CPU overhead", "Disables SQL parameterization", "Forces lazy loading on navigation properties", "Bypasses WHERE filters"], 0, "EXT-06: AsNoTracking improves read performance."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "external:EXT-06", "Which EF Core method performs eager loading of related entities in one query?",
         ["Include()", "Track()", "Detach()", "Skip()"], 0, "EXT-06: Include() eagerly loads relations."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "external:EXT-06", "What causes the N+1 query problem in an ORM?",
         ["Issuing one query for parents and then one extra query per parent for its children", "Selecting more than 10 columns", "Using parameterized queries", "Creating a unique index"], 0, "EXT-06: N+1 pattern."),
        ("dn_patterns_solid", "Design Patterns", "external:EXT-07", "What does the S in SOLID stand for?",
         ["Single Responsibility Principle", "Static Resolution Principle", "Safe Return Principle", "Scoped Resource Principle"], 0, "EXT-07: SRP."),
        ("dn_patterns_solid", "Design Patterns", "external:EXT-07", "What does Dependency Inversion Principle (DIP) recommend?",
         ["High-level modules should depend on abstractions, not concrete implementations", "Every class should instantiate its own SQL connection", "Use static global variables everywhere", "Avoid interfaces in business logic"], 0, "EXT-07: DIP."),
        ("dn_patterns_solid", "Design Patterns", "external:EXT-07", "Which SOLID principle says software entities should be open for extension but closed for modification?",
         ["Open/Closed Principle", "Liskov Substitution Principle", "Interface Segregation Principle", "Single Responsibility Principle"], 0, "EXT-07: OCP."),
        ("dn_patterns_solid", "Design Patterns", "external:EXT-08", "In xUnit, which attribute marks a parameterized test receiving multiple data rows?",
         ["[Theory]", "[Fact]", "[TestCase]", "[Setup]"], 0, "EXT-08: [Theory] marks parameterized tests."),
        ("dn_patterns_solid", "Design Patterns", "external:EXT-08", "In xUnit, which attribute marks a single non-parameterized unit test?",
         ["[Fact]", "[Theory]", "[InlineData]", "[Mock]"], 0, "EXT-08: [Fact]."),
        ("dn_generics_exceptions", "C# Fundamentals", "external:EXT-02", "What happens when you rethrow an exception using 'throw ex;' instead of 'throw;'?",
         ["Resets the original stack trace to the current line", "Preserves the original stack trace cleanly", "Prevents finally from executing", "Wraps it automatically in AggregateException"], 0, "EXT-02: use bare throw; to preserve stack trace."),
        ("dn_async_delegates", "Async and Delegates", "external:EXT-04", "How do you run multiple independent Tasks concurrently and await them all?",
         ["await Task.WhenAll(t1, t2)", "await t1; await t2;", "t1.Wait(); t2.Wait();", "Task.Run(() => {}).Result"], 0, "EXT-04: Task.WhenAll runs concurrently."),
        ("dn_async_delegates", "Async and Delegates", "external:EXT-04", "What type should be passed to async methods to support cooperative cancellation?",
         ["CancellationToken", "ThreadAbortFlag", "GCNotification", "MutexHandle"], 0, "EXT-04: CancellationToken."),
        ("dn_oop", "OOP", "external:EXT-07", "What does Liskov Substitution Principle require for a derived class?",
         ["It must be usable anywhere its base class is expected without breaking invariants", "It must be marked sealed", "It must override ToString()", "It must avoid constructors"], 0, "EXT-07: LSP."),
    ]
    for topic, skill, fact, q, opts, corr, exp in external_specs:
        add(topic, skill, fact, "pending", q, opts, corr, exp)

    return items


def _build_theory() -> list[dict]:
    def kp(text: str, weight: float = 1.0, syns: list[str] | None = None) -> dict:
        return {"text": text, "weight": weight, "synonyms": syns or []}

    base_prompts = [
        ("dn_fundamentals", "C# Fundamentals", "Explain the difference between value types and reference types in C#, including where value types are stored."),
        ("dn_fundamentals", "C# Fundamentals", "Explain boxing and unboxing in C# and what happens if unboxing uses the wrong type."),
        ("dn_fundamentals", "C# Fundamentals", "List all six access modifiers in C# and briefly describe each."),
        ("dn_fundamentals", "C# Fundamentals", "Compare string and StringBuilder in C#. When should you choose StringBuilder?"),
        ("dn_fundamentals", "C# Fundamentals", "Explain the difference between == and .Equals() in C# for strings and custom classes."),
        ("dn_fundamentals", "C# Fundamentals", "Explain nullable value types versus nullable reference types in C#."),
        ("dn_fundamentals", "C# Fundamentals", "Compare const and readonly in C# with respect to evaluation time and assignment."),
        ("dn_fundamentals", "C# Fundamentals", "Explain the ref, out, and in parameter modifiers in C#."),
        ("dn_oop", "OOP", "Explain the four pillars of OOP with brief C# examples."),
        ("dn_oop", "OOP", "Compare an abstract class and an interface in modern C# (C# 8+)."),
        ("dn_oop", "OOP", "Compare method overloading and method overriding in C#."),
        ("dn_oop", "OOP", "Explain runtime polymorphism with a short C# example."),
        ("dn_oop", "OOP", "What are sealed classes and sealed override methods, and when are they useful?"),
        ("dn_oop", "OOP", "Explain early binding versus late binding in C#."),
        ("dn_memory_gc", "Memory and Resources", "Compare the thread stack and managed heap in .NET."),
        ("dn_memory_gc", "Memory and Resources", "Explain the using statement and IDisposable in C#."),
        ("dn_memory_gc", "Memory and Resources", "Describe how .NET garbage collection generations (Gen 0, 1, 2) work."),
        ("dn_async_delegates", "Async and Delegates", "Explain delegates and events in C# and why events add safety over public delegate fields."),
        ("dn_async_delegates", "Async and Delegates", "Explain how async/await works for I/O-bound operations and why blocking with .Result is dangerous."),
        ("dn_async_delegates", "Async and Delegates", "How do you run multiple async tasks concurrently and support cancellation cleanly in C#?"),
        ("dn_generics_exceptions", "C# Fundamentals", "Explain why generics are preferred over non-generic collections like ArrayList in C#."),
        ("dn_generics_exceptions", "C# Fundamentals", "Explain try-catch-finally and the difference between throw; and throw ex;."),
        ("dn_collections_linq", "Collections and LINQ", "Explain deferred execution in LINQ and how to avoid unintended multiple enumerations."),
        ("dn_collections_linq", "Collections and LINQ", "Compare List<T>, Dictionary<K,V>, and HashSet<T> with typical lookup complexity."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "Compare INNER, LEFT, RIGHT, and FULL OUTER JOIN in SQL."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "Compare WHERE and HAVING in SQL with an example."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "Explain 1NF, 2NF, and 3NF database normalization and why primary/foreign keys matter."),
        ("dn_sql_ef", "Data Access (SQL and EF Core)", "Explain the N+1 query problem in EF Core and how Include() and AsNoTracking() help."),
        ("dn_aspnet_api", "ASP.NET Core", "Compare Transient, Scoped, and Singleton DI lifetimes in ASP.NET Core and explain captive dependency."),
        ("dn_patterns_solid", "Design Patterns", "Describe the SOLID principles and name two GoF design patterns you would use in a .NET API."),
    ]
    out = []
    for topic, skill, q in base_prompts:
        out.append({
            "track": "dotnet_developer",
            "topic": topic,
            "skill": skill,
            "question_text": q,
            "model_answer": f"A strong .NET answer accurately covers the core contract, trade-offs, and concrete C#/SQL usage for: {q}",
            "key_points": [
                kp("States the core definition accurately without misconceptions", 2.0),
                kp("Explains key difference, trade-off, or runtime behavior", 1.5),
                kp("Provides a concrete C#, .NET, or SQL usage example", 1.5),
            ],
            "common_misconceptions": ["Confuses compile-time rules with runtime behavior"],
            "difficulty_level": 2,
            "answer_type": "text",
            "is_scored": True,
        })
    return out


def _build_csharp_coding() -> list[dict]:
    specs = [
        ("LINQ Transaction Summary", "dn_linq_txn_agg", ["linq", "aggregation"],
         "Read CSV lines 'account,amount'. Using LINQ, group by account, sum amounts, and print sorted 'account:total' (2 decimals)."),
        ("Async Batch Fan-Out Simulation", "dn_async_whenall", ["async", "tasks"],
         "Read job durations (ms) and a timeout. Using Task.WhenAll and CancellationTokenSource, output 'DONE' or 'TIMEOUT' deterministically."),
        ("Generic Cache With Expiry", "dn_ttl_cache", ["generics", "caching"],
         "Process commands 'PUT k v ttl' and 'GET k ts' using a generic Cache<TKey,TValue> storing expiry timestamps."),
        ("Event-Driven Alert Pipeline", "dn_events_pipeline", ["delegates", "events"],
         "Implement a threshold monitor raising a C# event whenever a reading exceeds threshold, printing formatted alerts."),
        ("Repository With Constructor DI", "dn_repo_di", ["di", "patterns"],
         "Implement IUserRepository and InMemoryUserRepository injected into UserService to process ADD/GET commands."),
        ("Custom Domain Exception Handler", "dn_custom_exception", ["exceptions", "validation"],
         "Define InsufficientFundsException and process account transfers reporting specific error codes cleanly."),
        ("Order Discount Strategy Pattern", "dn_strategy_pattern", ["patterns", "oop"],
         "Define IDiscountStrategy with Percentage and Flat implementations selected by input code."),
        ("Log Severity Filter With Deferred IEnumerable", "dn_deferred_linq", ["linq", "parsing"],
         "Stream log lines through an iterator method yielding only WARN/ERROR entries matching a service filter."),
        ("Bracket Balance Validator Using Stack<char>", "dn_stack_validator", ["collections", "stack"],
         "Validate nested (), [], {} expressions using Stack<char> and print VALID or INVALID."),
        ("Deterministic Rate Limiter Service", "dn_rate_limiter_cs", ["systems", "collections"],
         "Implement a per-key sliding-window rate limiter using Queue<long> returning ALLOW or DENY."),
        ("Duplicate Email Detector With HashSet<string>", "dn_hashset_dedupe", ["collections", "strings"],
         "Normalize emails with StringComparer.OrdinalIgnoreCase and report first-seen unique vs duplicate entries."),
        ("CSV Report Builder With StringBuilder", "dn_stringbuilder_csv", ["strings", "formatting"],
         "Format normalized KPI summary lines efficiently using StringBuilder and deterministic invariant culture."),
    ]
    out = []
    for title, tag, tags, stmt in specs:
        out.append({
            "track": "dotnet_developer",
            "category": "coding",
            "problem_type": "csharp",
            "slot": "track_code",
            "language": "csharp",
            "estimated_minutes": 18,
            "concept_tag": tag,
            "concept_tags": tags,
            "difficulty": "hard",
            "difficulty_level": 4,
            "primary_skill": "C# Fundamentals",
            "title": title,
            "statement": f"C# (.NET 8, write from scratch; no starter code). {stmt}",
            "input_format": "Lines on standard input.",
            "output_format": "Deterministic lines on standard output.",
            "constraints": "Standard library only; offline .NET 8 sandbox (compile 20s, run 5s).",
            "starter_code": "",
            "reference_solution": "using System;\nclass Program { static void Main() { Console.WriteLine(\"TODO_COMPILE_VERIFY_IN_DOCKER\"); } }",
            "approach_notes": "Implement using idiomatic C# 8+ features, proper null handling, and InvariantCulture.",
            "sample_cases": [{"input": "sample1", "output": "sample1"}, {"input": "sample2", "output": "sample2"}],
            "hidden_cases": [{"input": f"h{i}", "output": f"h{i}"} for i in range(1, 7)],
            "review_status": "pending",
        })
    return out


def main() -> int:
    data_dir = _ROOT / "data" / "dotnet"
    data_dir.mkdir(parents=True, exist_ok=True)
    reports_dir = _ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    mcqs = _build_mcqs()
    theory = _build_theory()
    coding = _build_csharp_coding()

    (data_dir / "mcq.json").write_text(json.dumps(mcqs, indent=2), encoding="utf-8")
    (data_dir / "theory.json").write_text(json.dumps(theory, indent=2), encoding="utf-8")
    (data_dir / "coding.json").write_text(json.dumps(coding, indent=2), encoding="utf-8")

    csv_path = reports_dir / "dotnet_question_review.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["topic", "source_fact", "review_status", "question_text", "options", "correct_index"])
        for m in mcqs:
            w.writerow([m["topic"], m["source_fact"], m["review_status"], m["question_text"], " | ".join(m["options"]), m["correct_index"]])

    print(f"Wrote {len(mcqs)} MCQs ({sum(1 for m in mcqs if m['review_status']=='approved')} approved, {sum(1 for m in mcqs if m['review_status']=='pending')} pending)")
    print(f"Wrote {len(theory)} Theory items and {len(coding)} C# Coding items")
    print(f"Wrote review CSV to {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
