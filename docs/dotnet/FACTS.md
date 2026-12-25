# .NET Developer Track — Verified Fact Base (`FACTS.md`)

Only auto-approved .NET MCQs trace directly to a numbered fact (`F01`–`F28`) below.
External topics (`EXT-01`–`EXT-08`) are marked `review_status = "pending"` and excluded from exams until approved by an admin (`dotnet_allow_unreviewed = false` by default).

## C# Fundamentals
- **F01 (Value vs reference types):** Value types (structs, primitives, enums) are stored **inline where declared** — local variables usually on the stack, while fields of classes and elements of arrays live on the heap. Reference types (classes, strings, delegates, arrays) store a reference to an object allocated on the managed heap. *(Trap: never claim "value types always live on the stack".)*
- **F02 (Boxing and unboxing):** Boxing wraps a value type inside a `System.Object` (or interface) allocation on the heap; unboxing extracts the value type back out. Unboxing to the wrong target type throws `InvalidCastException`.
- **F03 (Access modifiers):** C# has six access modifiers: `public`, `private`, `protected`, `internal`, `protected internal`, and `private protected`.
- **F04 (`string` vs `StringBuilder`):** `string` is immutable — every modification allocates a new string object. `StringBuilder` uses a mutable buffer for efficient repeated concatenation or edits in loops.
- **F05 (`==` vs `.Equals()`):** On `string`, `==` compares **values** (characters), not references. On default reference types, `==` compares reference identity unless overloaded, and virtual `.Equals()` can be overridden for value equality.
- **F06 (Nullable types):** Nullable value types (`int?` / `Nullable<T>`) wrap a value type with `HasValue` and `Value` so it can hold `null`. Nullable reference types (`string?`) are a **compile-time** static analysis annotation (not a runtime wrapper).
- **F07 (`const` vs `readonly`):** `const` is a compile-time constant implicitly `static` and embedded at call sites. `readonly` is evaluated at runtime and can be assigned at declaration or inside a constructor.
- **F08 (`ref`, `out`, and `in`):** `ref` passes a variable by reference for read/write (must be initialized before calling). `out` passes by reference and **must be assigned before the method returns**. `in` passes a **read-only reference** avoiding copies without allowing mutation.

## OOP
- **F09 (Four pillars):** Encapsulation (hiding internal state behind controlled members), Inheritance (reusing/extending base class contracts), Polymorphism (one interface/base type, multiple implementations), and Abstraction (exposing essential behavior while hiding details).
- **F10 (Abstract class vs interface):** Abstract classes can hold instance fields/state, constructors, and non-public members, and a class can inherit only one. A class can implement multiple interfaces; since C# 8, interfaces can define default interface method implementations but still cannot declare instance fields.
- **F11 (Overloading vs overriding):** Method overloading defines multiple methods with the same name and different parameter lists and is resolved at **compile time**. Method overriding (`virtual`/`override`) replaces a base implementation and is resolved at **runtime**.
- **F12 (Polymorphism example):** Storing a `Dog` or `Cat` in an `Animal` variable and calling a `virtual`/`override` `Speak()` method dispatches to the derived type's implementation at runtime.
- **F13 (Sealed classes):** Marking a class `sealed` prevents other classes from inheriting from it; marking an overridden method `sealed override` prevents further overriding in subclasses.
- **F14 (Early vs late binding):** Early binding resolves method calls at compile time using declared types (static methods, overloads, non-virtual calls). Late binding resolves calls at runtime (virtual dispatch, reflection, `dynamic`).

## SQL Basics
- **F15 (JOIN types):** `INNER JOIN` returns matching rows only; `LEFT JOIN` keeps all left rows (NULLs for unmatched right); `RIGHT JOIN` keeps all right rows; `FULL OUTER JOIN` keeps all rows from both sides.
- **F16 (`WHERE` vs `HAVING`):** `WHERE` filters individual rows before `GROUP BY` and cannot reference aggregates; `HAVING` filters groups after `GROUP BY` and can use aggregates like `COUNT`/`SUM`.
- **F17 (Normalization):** Organizing relational tables to reduce redundancy and update anomalies (1NF atomic values, 2NF no partial dependencies on composite key, 3NF no transitive dependencies on non-key columns).
- **F18 (Primary and foreign keys):** A primary key uniquely identifies each row in a table (NOT NULL, unique). A foreign key references a primary/unique key in another table to enforce referential integrity.
- **F19 (Second highest salary):** Distinct ranking (`ORDER BY salary DESC LIMIT 1 OFFSET 1` or subquery `WHERE salary < (SELECT MAX(salary) ...)` or `DENSE_RANK() = 2`) handles duplicate top salaries correctly.

## Memory, Async, Generics, Exceptions, Patterns
- **F20 (Stack vs heap):** The stack stores call frames and short-lived local value types in LIFO order. The managed heap stores reference-type instances (and boxed values/fields of classes) reclaimed by the garbage collector.
- **F21 (Delegates and events):** A delegate is a type-safe function pointer encapsulating method signature(s). An `event` wraps a delegate so external subscribers can only `+=` / `-=` and cannot invoke or overwrite the delegate directly.
- **F22 (`async`/`await` and why):** `async`/`await` enables non-blocking asynchronous I/O by freeing the calling thread while awaiting a `Task`, improving scalability and UI responsiveness without spawning extra threads for I/O waits.
- **F23 (Generics):** Generics (`List<T>`, `Dictionary<K,V>`) provide compile-time type safety, code reuse, and avoid boxing/unboxing overhead for value types.
- **F24 (`try-catch-finally`):** `try` wraps risky code, `catch` handles specific exceptions (most specific first), and `finally` always runs for cleanup regardless of whether an exception occurred.
- **F25 (`using` statement):** The `using` statement (or `using var`) guarantees `Dispose()` is called on an `IDisposable` object when leaving scope, even if an exception is thrown.
- **F26 (Design patterns):** Common GoF patterns include Singleton (single shared instance), Factory (centralized object creation), Strategy (swappable algorithms), Observer (publish/subscribe notifications), and Repository (abstracting data access).

## External Topics (Pending Mentor Review)
- **EXT-01:** LINQ deferred execution (`IEnumerable<T>` vs `ToList()`).
- **EXT-02:** Collections (`List<T>`, `Dictionary<K,V>`, `HashSet<T>`, `ConcurrentDictionary<K,V>`).
- **EXT-03:** Garbage Collection generations (Gen 0/1/2, LOH) and `IDisposable` pattern.
- **EXT-04:** ASP.NET Core dependency injection lifetimes (Transient, Scoped, Singleton).
- **EXT-05:** ASP.NET Core middleware pipeline and endpoint routing.
- **EXT-06:** EF Core change tracking (`AsNoTracking`), lazy vs eager (`Include`) loading, N+1.
- **EXT-07:** SOLID principles (SRP, OCP, LSP, ISP, DIP).
- **EXT-08:** Unit testing in .NET with xUnit (`[Fact]`, `[Theory]`, mocking dependencies).
