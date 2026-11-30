# Plugging In `clangd-mcp` (Recommended P1 Upgrade for C++ Kernels)

This skill works out-of-the-box with `git grep` + `read_file`, but on a 4,500-file C++
database kernel with heavy macros (`ENABLE_MULTIPLE_NODES`, `ENABLE_HTAP`, `PG_TRY`,
`u_sess`/`t_thrd`), attaching a compiler-grade **`clangd-mcp`** server cuts Hunter/Skeptic
turn count by ~50% and eliminates macro/overload ambiguity.

## Setup Steps (Team Infrastructure)

1. **Reuse CI `compile_commands.json`**:
   When building openGauss/GaussDB with CMake, pass `-DCMAKE_EXPORT_COMPILE_COMMANDS=ON`
   (or copy the nightly CI artifact) into `<repo-root>/compile_commands.json`.
2. **Register a `clangd-mcp` server** in your Antigravity `mcp_config.json` or Claude Code
   `.mcp.json` pointing at `<repo-root>` and `<repo-root>/compile_commands.json`.
3. **How Hunters & Skeptics Use It (Navigation Only — Never AST Rules)**:
   - Use `find_references` for **Axis A** (all reads/writes/frees of a struct field or
     hash table) and **Axis C** (all call sites of a sensitive primitive).
   - Use `call_hierarchy` (incoming) in **Skeptic Stage 4a** to verify reachability,
     upstream lock acquisition, and single-threaded phases in 1 call instead of 5 greps.
   - Use `type_hierarchy` for **Axis B** to automatically discover all subclasses of a
     base class (e.g., all `OpFusion` subclasses, all `IndexAmRoutine` / `Scan` handlers).
