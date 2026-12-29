//! Temporary test transport only. All compiler behavior comes from the pinned
//! reference libraries or the MNCS source under test. No replacement semantics.
use mncs_codegen::{configuration_for_backend, target_for_backend, OwnedExecutionSession};
use mncs_compiler::{
    native_host_identities, ModuleResolver, NullResolver, ReferenceCompiler,
    REFERENCE_LANGUAGE_PROFILE,
};
use mncs_model::{
    ArtifactRepresentation, BackendConfiguration, BodyExecutionSession, BuildHostIdentity,
    CompilerHostIdentity, CompilerImplementationIdentity, ExecutionRequest, HostGenericSeedRequest,
    SemanticId, TargetContractRef,
};
use mncs_syntax::{SourceArtifactKind, SourceEnvelope};
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{File, OpenOptions},
    io::{self, BufRead, BufReader, BufWriter, Read, Write},
    sync::{Mutex, OnceLock},
    time::{Instant, SystemTime, UNIX_EPOCH},
};

mod application;
mod cache_retention;
mod provider;
#[path = "../../vm_emit.rs"]
mod vm_emit;

static TELEMETRY_ORIGIN: OnceLock<Instant> = OnceLock::new();
static TELEMETRY_WRITER: OnceLock<Option<Mutex<BufWriter<File>>>> = OnceLock::new();

struct CountingWriter<W> {
    inner: W,
    bytes_written: u64,
}

impl<W> CountingWriter<W> {
    fn new(inner: W) -> Self {
        Self {
            inner,
            bytes_written: 0,
        }
    }

    fn bytes_written(&self) -> u64 {
        self.bytes_written
    }
}

impl<W: Write> Write for CountingWriter<W> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        let written = self.inner.write(bytes)?;
        self.bytes_written = self.bytes_written.saturating_add(written as u64);
        Ok(written)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.inner.flush()
    }
}

fn telemetry_enabled() -> bool {
    matches!(
        std::env::var("MNCS_PROBE_TELEMETRY").as_deref(),
        Ok("1" | "true")
    )
}

fn trace_event(mut event: Value) {
    if !telemetry_enabled() {
        return;
    }
    let origin = TELEMETRY_ORIGIN.get_or_init(Instant::now);
    let Some(fields) = event.as_object_mut() else {
        return;
    };
    fields.insert("pid".to_owned(), json!(std::process::id()));
    fields.insert(
        "process_elapsed_ms".to_owned(),
        json!(origin.elapsed().as_secs_f64() * 1000.0),
    );
    let Ok(line) = serde_json::to_vec(&event) else {
        return;
    };
    let trace_path = std::env::var_os("MNCS_PROBE_TRACE_PATH");
    if let Some(path) = trace_path {
        let writer = TELEMETRY_WRITER.get_or_init(|| {
            OpenOptions::new()
                .create(true)
                .append(true)
                .open(path)
                .ok()
                .map(|file| Mutex::new(BufWriter::new(file)))
        });
        if let Some(writer) = writer {
            if let Ok(mut writer) = writer.lock() {
                let _ = writer.write_all(&line);
                let _ = writer.write_all(b"\n");
                let _ = writer.flush();
                return;
            }
        }
    }
    eprintln!("{}", String::from_utf8_lossy(&line));
}

fn proc_self_memory_telemetry() -> (Option<u64>, Option<u64>) {
    let Ok(status) = std::fs::read_to_string("/proc/self/status") else {
        return (None, None);
    };
    let mut rss_bytes = None;
    let mut hwm_bytes = None;
    for line in status.lines() {
        if let Some(rest) = line.strip_prefix("VmRSS:") {
            rss_bytes = rest
                .split_whitespace()
                .next()
                .and_then(|v| v.parse::<u64>().ok())
                .map(|kb| kb.saturating_mul(1024));
        } else if let Some(rest) = line.strip_prefix("VmHWM:") {
            hwm_bytes = rest
                .split_whitespace()
                .next()
                .and_then(|v| v.parse::<u64>().ok())
                .map(|kb| kb.saturating_mul(1024));
        }
        if rss_bytes.is_some() && hwm_bytes.is_some() {
            break;
        }
    }
    (rss_bytes, hwm_bytes)
}

fn compact_response_env_enabled() -> bool {
    matches!(
        std::env::var("MNCS_PROBE_COMPACT_RESPONSE").as_deref(),
        Ok("1" | "true")
    )
}

fn trace_phase(phase: &str, started: Instant, details: Value) {
    if !telemetry_enabled() {
        return;
    }
    let mut fields = details.as_object().cloned().unwrap_or_default();
    fields.insert("event".to_owned(), json!("phase"));
    fields.insert("phase".to_owned(), json!(phase));
    fields.insert(
        "duration_ms".to_owned(),
        json!(started.elapsed().as_secs_f64() * 1000.0),
    );
    let (rss_bytes, hwm_bytes) = proc_self_memory_telemetry();
    if let Some(rss) = rss_bytes {
        fields.entry("rss_bytes").or_insert_with(|| json!(rss));
    }
    if let Some(hwm) = hwm_bytes {
        fields.entry("hwm_bytes").or_insert_with(|| json!(hwm));
    }
    trace_event(Value::Object(fields));
}

fn trace_mncs_function_execution(
    started: Instant,
    executor: &str,
    backend: Option<&str>,
    request: &ExecutionRequest,
    status: mncs_model::ExecutionStatus,
    steps: u64,
    retained_session_reused: bool,
) {
    let reported_steps_semantics = match backend {
        Some("research-bytecode") => "research-bytecode execution budget units",
        Some("canonical-vm") => "canonical VM reported steps",
        Some("cranelift") => "not an instruction-count metric",
        Some(_) => "backend-specific; UNKNOWN",
        None => "reference body-executor steps",
    };
    trace_phase(
        "mncs_function_execution",
        started,
        json!({
            "executor": executor,
            "backend": backend,
            "target_module": request.target.module,
            "target_function": request.target.function,
            "step_budget": request.step_budget,
            "reported_steps": steps,
            "reported_status": serde_json::to_value(status).unwrap_or(Value::Null),
            "reported_steps_semantics": reported_steps_semantics,
            "retained_session_reused": retained_session_reused
        }),
    );
}

fn trace_mncs_function_execution_begin(
    executor: &str,
    backend: Option<&str>,
    request: &ExecutionRequest,
    retained_session_reused: bool,
) {
    trace_event(json!({
        "event": "phase_begin",
        "phase": "mncs_function_execution",
        "executor": executor,
        "backend": backend,
        "target_module": request.target.module,
        "target_function": request.target.function,
        "step_budget": request.step_budget,
        "retained_session_reused": retained_session_reused
    }));
}

fn backend_probe_emissions() -> BTreeSet<ArtifactRepresentation> {
    // This probe consumes only the executable backend artifact. The compiler
    // still performs its semantic, HIR, SSA, and lowering work, but retaining
    // those additional emissions in the returned result duplicates large
    // compiler values that this execution path never inspects.
    [ArtifactRepresentation::BackendArtifact]
        .into_iter()
        .collect()
}

struct Sources(BTreeMap<String, SourceEnvelope>);
impl ModuleResolver for Sources {
    fn resolve(&self, name: &str) -> Option<SourceEnvelope> {
        self.0.get(name).cloned()
    }
}
fn envelope(text: String) -> SourceEnvelope {
    SourceEnvelope::inline(SourceArtifactKind::Program, "probe", text)
}

fn library_module_relative_path(module: &str) -> Option<std::path::PathBuf> {
    let suffix = module.strip_prefix("mncs.")?;
    let parts: Vec<&str> = suffix.split('.').collect();
    if parts.len() < 3
        || !parts.last().is_some_and(|version| {
            version.starts_with('v') && version[1..].chars().all(|c| c.is_ascii_digit())
        })
        || parts.iter().any(|part| {
            part.is_empty()
                || !part.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
        })
    {
        return None;
    }
    let mut relative = std::path::PathBuf::new();
    for part in &parts[..parts.len() - 1] {
        relative.push(part);
    }
    relative.set_extension("mncs");
    Some(relative)
}

fn load_probe_library_modules(
    sources: &mut Sources,
    loaded_source_bytes: &mut usize,
) -> BTreeMap<String, String> {
    let requested = std::env::var("MNCS_PROBE_LIBRARY_MODULES").unwrap_or_default();
    let mut pending: BTreeSet<String> = requested
        .split(',')
        .map(str::trim)
        .filter(|module| !module.is_empty())
        .map(str::to_owned)
        .collect();
    if pending.is_empty() {
        return BTreeMap::new();
    }
    let roots: Vec<std::path::PathBuf> = std::env::var_os("MNCS_LIBRARY_PATH")
        .map(|value| std::env::split_paths(&value).collect())
        .unwrap_or_default();
    assert!(!roots.is_empty(), "MNCS_PROBE_LIBRARY_MODULES needs MNCS_LIBRARY_PATH");

    let mut loaded = BTreeMap::new();
    while let Some(module) = pending.pop_first() {
        if loaded.contains_key(&module) || sources.0.contains_key(&module) {
            continue;
        }
        let Some(relative) = library_module_relative_path(&module) else {
            continue;
        };
        let path = roots
            .iter()
            .map(|root| root.join(&relative))
            .find(|path| path.is_file())
            .unwrap_or_else(|| {
                panic!("MNCS probe library module {module} not found at {relative:?}")
            });
        let text = std::fs::read_to_string(&path)
            .unwrap_or_else(|error| panic!("read MNCS probe library module {module}: {error}"));
        *loaded_source_bytes += text.len();
        sources.0.insert(module.clone(), envelope(text.clone()));
        for line in text.lines() {
            let Some(declaration) = line.trim().strip_prefix("use ") else {
                continue;
            };
            let imported = declaration
                .split_whitespace()
                .next()
                .unwrap_or_default()
                .trim_end_matches(';');
            if imported.starts_with("mncs.")
                && !sources.0.contains_key(imported)
                && !loaded.contains_key(imported)
            {
                pending.insert(imported.to_owned());
            }
        }
        loaded.insert(module, text);
    }
    loaded
}

/// Cache key schema. Bump whenever cache read/write logic changes: a
/// logic change without a bump could otherwise misread old entries.
const PROBE_CACHE_SCHEMA: &str = "probe-cache-v3";
const TOOLCHAIN_IDENTITY_SCHEMA: &str = "probe-toolchain/1";
const UNKNOWN_IDENTITY_PART: &str = "unknown";

/// Every identity capable of changing probe elaboration, lowering, or
/// artifact semantics. Bound into the cache key and echoed into each
/// entry, so a Stage-0 repin, backend/adapter change, host change, or
/// toolchain change is a miss, never a false hit. A repin produces
/// misses exactly where these identities changed; entries whose stored
/// identity still matches remain reusable.
#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
struct ToolchainIdentity {
    schema: String,
    /// Declared Stage-0 pin from mncs-language.lock.json.
    lock_revision: String,
    lock_source_profile: String,
    /// Actually provisioned Stage-0 revision from .bootstrap/revision.
    provisioned_revision: String,
    /// Exact digest of the provisioned Stage-0 source tree (the crates
    /// this probe links, plus embedded files such as the stdlib bundle).
    bootstrap_tree_sha256: String,
    /// Exact dependency versions (including the Cranelift release).
    bootstrap_cargo_lock_sha256: String,
    /// The reference driver identities used for elaboration/lowering.
    compiler_implementation: CompilerImplementationIdentity,
    pipeline_identity: SemanticId,
    language_profile: String,
    /// Backend name, full adapter configuration, and target contract.
    backend_name: Option<String>,
    backend_configuration: Option<BackendConfiguration>,
    target: Option<TargetContractRef>,
    /// Host identities (native artifacts are host-sensitive) and the
    /// actual rustc that built this probe binary's toolchain.
    compiler_host: CompilerHostIdentity,
    build_host: BuildHostIdentity,
    rustc_version: String,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
struct FrontendDependencySource {
    module: String,
    source_sha256: String,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
struct FrontendResolvedModule {
    requested_module: String,
    declared_module: String,
    module_identity: String,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
struct FrontendCacheMetadata {
    schema: String,
    module: String,
    module_source_sha256: String,
    dependency_semantic_ids: Vec<String>,
    dependency_sources: Vec<FrontendDependencySource>,
    resolved_modules: Vec<FrontendResolvedModule>,
}

#[derive(serde::Serialize)]
struct ProbeCacheEntry<'a> {
    identity: &'a ToolchainIdentity,
    program: &'a mncs_model::Program,
    artifact: Option<&'a mncs_model::BackendArtifact>,
    #[serde(skip_serializing_if = "Option::is_none")]
    frontend: Option<&'a FrontendCacheMetadata>,
}

#[derive(serde::Deserialize)]
struct ProbeCacheProgramEntry {
    identity: ToolchainIdentity,
    program: mncs_model::Program,
    #[serde(default)]
    frontend: Option<FrontendCacheMetadata>,
}

#[derive(serde::Deserialize)]
struct ProbeCacheBackendEntry {
    identity: ToolchainIdentity,
    program: mncs_model::Program,
    artifact: Option<mncs_model::BackendArtifact>,
    #[serde(default)]
    frontend: Option<FrontendCacheMetadata>,
}

/// An artifact whose immutable identity was checked at the cache or compiler
/// emission boundary. Keeping that fact with the value lets this probe reuse
/// the language-owned admitted-session API without hashing the full payload
/// again for diagnostic summaries or retained-session construction.
struct VerifiedBackendArtifact(mncs_model::BackendArtifact);

/// Optional exact callable roots for backend-only compilation. Frontend
/// elaboration still produces and validates the complete Program; this
/// projection only narrows the executable artifact to those roots and their
/// semantic call closure.
#[derive(Debug, Clone, PartialEq, Eq)]
struct BackendRootSelection {
    selectors: Vec<String>,
}

#[derive(Debug)]
struct BackendProgramProjection {
    program: mncs_model::Program,
    root_function_identities: Vec<String>,
    included_function_identities: Vec<String>,
    body_function_count: usize,
    original_function_count: usize,
    retained_specialization_count: usize,
}

fn parse_backend_root_selection(
    raw: Option<String>,
) -> Result<Option<BackendRootSelection>, String> {
    let Some(raw) = raw else {
        return Ok(None);
    };
    let mut selectors: Vec<String> = raw
        .split(',')
        .map(str::trim)
        .filter(|value| !value.is_empty())
        .map(str::to_owned)
        .collect();
    selectors.sort();
    selectors.dedup();
    if selectors.is_empty() {
        return Ok(None);
    }
    Ok(Some(BackendRootSelection { selectors }))
}

fn backend_root_cache_key(base_key: &str, selection: &BackendRootSelection) -> String {
    let selectors =
        serde_json::to_string(&selection.selectors).expect("backend root selectors serialize");
    // This version covers both the requested roots and the projection rule:
    // generic declarations remain as provenance, with their template bodies
    // excluded when concrete specializations provide the executable bodies.
    let input = format!("probe-backend-root-closure/2\n{base_key}\n{selectors}");
    mncs_model::sha256_hex(input.as_bytes())
}

fn select_backend_root_functions<'a>(
    program: &'a mncs_model::Program,
    selection: &BackendRootSelection,
) -> Result<
    (
        BTreeMap<mncs_model::SemanticId, &'a mncs_model::Function>,
        BTreeSet<mncs_model::SemanticId>,
    ),
    String,
> {
    use mncs_model::function_id;

    let mut functions_by_identity = BTreeMap::new();
    let mut identities_by_name: BTreeMap<&str, Vec<mncs_model::SemanticId>> = BTreeMap::new();
    for function in &program.functions {
        let identity = function_id(function.identity_namespace(&program.module), &function.name);
        if functions_by_identity
            .insert(identity.clone(), function)
            .is_some()
        {
            return Err(format!(
                "Program contains duplicate function identity {}",
                identity.0
            ));
        }
        identities_by_name
            .entry(function.name.as_str())
            .or_default()
            .push(identity);
    }

    let mut selected_roots = BTreeSet::new();
    for selector in &selection.selectors {
        let (requested_namespace, requested_name) = selector
            .rsplit_once("::")
            .map_or((None, selector.as_str()), |(namespace, name)| {
                (Some(namespace), name)
            });
        let candidates: Vec<_> = identities_by_name
            .get(requested_name)
            .into_iter()
            .flatten()
            .filter(|identity| {
                requested_namespace.is_none_or(|namespace| {
                    let function = functions_by_identity
                        .get(*identity)
                        .expect("identity index is consistent");
                    function.identity_namespace(&program.module) == namespace
                })
            })
            .cloned()
            .collect();
        match candidates.as_slice() {
            [identity] => {
                selected_roots.insert(identity.clone());
            }
            [] => {
                return Err(format!(
                    "backend root selector {selector:?} does not identify a function in {}",
                    program.module
                ));
            }
            _ => {
                return Err(format!(
                    "backend root selector {selector:?} is ambiguous; use namespace::function (candidates: {})",
                    candidates
                        .iter()
                        .map(|identity| identity.0.as_str())
                        .collect::<Vec<_>>()
                        .join(", ")
                ));
            }
        }
    }
    Ok((functions_by_identity, selected_roots))
}

fn executable_backend_root_exports(
    program: &mncs_model::Program,
    selection: &BackendRootSelection,
) -> Result<BTreeSet<(String, String)>, String> {
    let (functions_by_identity, roots) = select_backend_root_functions(program, selection)?;
    let mut executable_roots = BTreeSet::new();
    for root in roots {
        let function = functions_by_identity
            .get(&root)
            .expect("selected root exists");
        if function.generic_params.is_empty() {
            executable_roots.insert(root);
            continue;
        }
        let specializations: Vec<_> = program
            .generic_specializations
            .iter()
            .filter(|record| record.generic_function == root)
            .map(|record| record.specialization_function.clone())
            .collect();
        if specializations.is_empty() {
            return Err(format!(
                "generic backend root {} has no concrete specialization in this Program",
                root.0
            ));
        }
        executable_roots.extend(specializations);
    }
    executable_roots
        .into_iter()
        .map(|identity| {
            let function = functions_by_identity.get(&identity).ok_or_else(|| {
                format!(
                    "backend executable root {} has no function declaration",
                    identity.0
                )
            })?;
            Ok((
                function.identity_namespace(&program.module).to_owned(),
                function.name.clone(),
            ))
        })
        .collect()
}

fn backend_program_projection(
    program: mncs_model::Program,
    selection: &BackendRootSelection,
) -> Result<BackendProgramProjection, String> {
    use mncs_model::{function_id, BodyOperationKind};

    let program_module = program.module.clone();
    let original_function_count = program.functions.len();
    let function_identity = |function: &mncs_model::Function| {
        function_id(function.identity_namespace(&program_module), &function.name)
    };
    let (functions_by_identity, selected_roots) =
        select_backend_root_functions(&program, selection)?;

    // Selecting a generic declaration means selecting its current concrete
    // specializations as executable roots. Keep the declaration itself too:
    // specialization provenance is part of the Program contract.
    let mut metadata_only = BTreeSet::new();
    let mut pending = Vec::new();
    for root in &selected_roots {
        let function = functions_by_identity
            .get(root)
            .expect("selected root exists");
        if !function.generic_params.is_empty() {
            let specializations: Vec<_> = program
                .generic_specializations
                .iter()
                .filter(|record| &record.generic_function == root)
                .map(|record| record.specialization_function.clone())
                .collect();
            if specializations.is_empty() {
                return Err(format!(
                    "generic backend root {} has no concrete specialization in this Program",
                    root.0
                ));
            }
            metadata_only.insert(root.clone());
            pending.extend(specializations);
        } else {
            pending.push(root.clone());
        }
    }

    let mut included = metadata_only.clone();
    let mut body_closure = BTreeSet::new();
    while let Some(identity) = pending.pop() {
        if !body_closure.insert(identity.clone()) {
            continue;
        }
        included.insert(identity.clone());
        metadata_only.remove(&identity);
        let function = functions_by_identity.get(&identity).ok_or_else(|| {
            format!(
                "backend call closure references missing function identity {}",
                identity.0
            )
        })?;

        // Retain each generic declaration that owns a selected specialization
        // so the corresponding specialization record remains auditable.
        for record in program
            .generic_specializations
            .iter()
            .filter(|record| record.specialization_function == identity)
        {
            included.insert(record.generic_function.clone());
            metadata_only.insert(record.generic_function.clone());
        }

        let Some(body) = &function.body else {
            continue;
        };
        for block in &body.blocks {
            for operation in &block.operations {
                if let BodyOperationKind::Call { function, .. } = &operation.kind {
                    pending.push(function.clone());
                }
            }
        }
        for iteration in &body.bounded_iterations {
            pending.extend(iteration.callees.iter().cloned());
        }
    }

    let root_function_identities: Vec<_> = selected_roots
        .iter()
        .map(|identity| identity.0.clone())
        .collect();
    let included_function_identities: Vec<_> =
        included.iter().map(|identity| identity.0.clone()).collect();
    let mut projected = program;
    projected.functions.retain_mut(|function| {
        let identity = function_identity(function);
        if !included.contains(&identity) {
            return false;
        }
        if metadata_only.contains(&identity) && !body_closure.contains(&identity) {
            // The complete source Program has already gone through frontend
            // verification. Generic declarations remain as specialization
            // provenance and signature dependencies; their concrete,
            // rewritten instances carry the executable bodies for this root.
            function.body = None;
        }
        true
    });
    projected.generic_specializations.retain(|record| {
        included.contains(&record.generic_function)
            && included.contains(&record.specialization_function)
    });
    let body_function_count = projected
        .functions
        .iter()
        .filter(|function| function.body.is_some())
        .count();
    let retained_specialization_count = projected.generic_specializations.len();
    let validation = projected.validate();
    if !validation.valid {
        return Err(format!(
            "backend root closure is not a valid semantic Program: {}",
            validation
                .errors
                .iter()
                .map(|error| format!("{} at {}: {}", error.code, error.path, error.message))
                .collect::<Vec<_>>()
                .join("; ")
        ));
    }
    Ok(BackendProgramProjection {
        program: projected,
        root_function_identities,
        included_function_identities,
        body_function_count,
        original_function_count,
        retained_specialization_count,
    })
}

fn compile_backend_program(
    compiler: &ReferenceCompiler,
    backend: &str,
    module: &str,
    program: &mncs_model::Program,
) -> VerifiedBackendArtifact {
    let emit = backend_probe_emissions();
    let request_started = Instant::now();
    let request = compiler
        .request_for_program_with_backend(program, emit, backend)
        .unwrap_or_else(|error| panic!("{backend} request for {module}: {error:?}"));
    trace_phase(
        "backend_request_construction",
        request_started,
        json!({"module": module, "backend": backend}),
    );
    trace_event(json!({
        "event": "phase_begin",
        "phase": "backend_compilation",
        "module": module,
        "backend": backend
    }));
    let compile_started = Instant::now();
    let mut result = compiler.compile(request, program);
    let artifact = result
        .emissions
        .backend
        .take()
        .unwrap_or_else(|| panic!("{backend} emitted no artifact for {module}: {result:?}"));
    drop(result);
    let payload_bytes = artifact.bytes_hex.len() / 2;
    let artifact = VerifiedBackendArtifact::verify(artifact);
    trace_phase(
        "backend_compilation",
        compile_started,
        json!({
            "module": module,
            "backend": backend,
            "artifact_kind": artifact.as_ref().map(|artifact| artifact.artifact().artifact_kind.as_str()),
            "artifact_payload_bytes": payload_bytes,
            "identity_valid": artifact.is_ok()
        }),
    );
    artifact.unwrap_or_else(|_| {
        panic!("{backend} emitted an artifact with an invalid identity for {module}")
    })
}

impl VerifiedBackendArtifact {
    fn verify(artifact: mncs_model::BackendArtifact) -> Result<Self, mncs_model::BackendArtifact> {
        if artifact.identity_is_valid() {
            Ok(Self(artifact))
        } else {
            Err(artifact)
        }
    }

    fn artifact(&self) -> &mncs_model::BackendArtifact {
        &self.0
    }

    fn into_artifact(self) -> mncs_model::BackendArtifact {
        self.0
    }
}

fn gather_toolchain_identity(
    backend_name: Option<&str>,
    lock_path: &std::path::Path,
    bootstrap_dir: &std::path::Path,
) -> ToolchainIdentity {
    let (lock_revision, lock_source_profile) = read_lock_pin(lock_path);
    let provisioned_revision = read_trimmed_file(&bootstrap_dir.join("revision"))
        .unwrap_or_else(|| UNKNOWN_IDENTITY_PART.to_owned());
    let bootstrap_tree_sha256 = hash_tree(bootstrap_dir);
    let bootstrap_cargo_lock_sha256 = hash_optional_file(&bootstrap_dir.join("Cargo.lock"));
    let compiler = ReferenceCompiler::default();
    let (compiler_host, build_host) = native_host_identities();
    let rustc_version = std::process::Command::new("rustc")
        .arg("--version")
        .output()
        .ok()
        .filter(|output| output.status.success())
        .map(|output| String::from_utf8_lossy(&output.stdout).trim().to_owned())
        .filter(|version| !version.is_empty())
        .unwrap_or_else(|| UNKNOWN_IDENTITY_PART.to_owned());
    ToolchainIdentity {
        schema: TOOLCHAIN_IDENTITY_SCHEMA.to_owned(),
        lock_revision,
        lock_source_profile,
        provisioned_revision,
        bootstrap_tree_sha256,
        bootstrap_cargo_lock_sha256,
        compiler_implementation: compiler.identity.clone(),
        pipeline_identity: compiler.pipeline.identity.clone(),
        language_profile: REFERENCE_LANGUAGE_PROFILE.to_owned(),
        backend_name: backend_name.map(str::to_owned),
        backend_configuration: backend_name.and_then(configuration_for_backend),
        target: backend_name.and_then(target_for_backend),
        compiler_host,
        build_host,
        rustc_version,
    }
}

fn read_lock_pin(lock_path: &std::path::Path) -> (String, String) {
    let unknown = || {
        (
            UNKNOWN_IDENTITY_PART.to_owned(),
            UNKNOWN_IDENTITY_PART.to_owned(),
        )
    };
    let raw = match std::fs::read_to_string(lock_path) {
        Ok(raw) => raw,
        Err(_) => return unknown(),
    };
    let lock: serde_json::Value = match serde_json::from_str(&raw) {
        Ok(lock) => lock,
        Err(_) => return unknown(),
    };
    let revision = lock
        .get("revision")
        .and_then(serde_json::Value::as_str)
        .unwrap_or(UNKNOWN_IDENTITY_PART);
    let profile = lock
        .get("source_profile")
        .and_then(serde_json::Value::as_str)
        .unwrap_or(UNKNOWN_IDENTITY_PART);
    (revision.to_owned(), profile.to_owned())
}

fn read_trimmed_file(path: &std::path::Path) -> Option<String> {
    std::fs::read_to_string(path)
        .ok()
        .map(|text| text.trim().to_owned())
        .filter(|text| !text.is_empty())
}

fn hash_optional_file(path: &std::path::Path) -> String {
    std::fs::read(path)
        .map(|bytes| mncs_model::sha256_hex(&bytes))
        .unwrap_or_else(|_| UNKNOWN_IDENTITY_PART.to_owned())
}

/// Exact digest of the provisioned Stage-0 tree: every file's relative
/// path and bytes, sorted, excluding the Cargo build output directories
/// (`target/` and `target-verification/`). Any semantic change in the
/// linked tree changes the key.
fn hash_tree(root: &std::path::Path) -> String {
    fn visit(
        dir: &std::path::Path,
        root: &std::path::Path,
        files: &mut Vec<(String, Vec<u8>)>,
    ) -> bool {
        let entries = match std::fs::read_dir(dir) {
            Ok(entries) => entries,
            Err(_) => return false,
        };
        let mut entries: Vec<_> = entries.filter_map(|entry| entry.ok()).collect();
        entries.sort_by(|a, b| a.file_name().cmp(&b.file_name()));
        for entry in entries {
            if matches!(
                entry.file_name().to_str(),
                Some("target" | "target-verification")
            ) {
                continue;
            }
            let path = entry.path();
            let rel = path
                .strip_prefix(root)
                .unwrap_or(&path)
                .to_string_lossy()
                .replace('\\', "/");
            match entry.file_type() {
                Ok(kind) if kind.is_dir() => {
                    if !visit(&path, root, files) {
                        return false;
                    }
                }
                Ok(kind) if kind.is_file() => match std::fs::read(&path) {
                    Ok(bytes) => files.push((rel, bytes)),
                    Err(_) => return false,
                },
                _ => match std::fs::read_link(&path) {
                    Ok(target) => files.push((rel, target.to_string_lossy().as_bytes().to_vec())),
                    Err(_) => return false,
                },
            }
        }
        true
    }
    let mut files = Vec::new();
    if !visit(root, root, &mut files) {
        return UNKNOWN_IDENTITY_PART.to_owned();
    }
    let mut buffer = Vec::new();
    for (rel, bytes) in &files {
        buffer.extend_from_slice(rel.as_bytes());
        buffer.push(0);
        buffer.extend_from_slice(bytes);
        buffer.push(0);
    }
    mncs_model::sha256_hex(&buffer)
}

fn cache_key_hex(
    toolchain: &ToolchainIdentity,
    module: &str,
    closure: &[(String, String)],
    seeds_raw: &str,
) -> String {
    let mut input = String::from(PROBE_CACHE_SCHEMA);
    input.push('\n');
    input.push_str(&serde_json::to_string(toolchain).expect("toolchain identity serializes"));
    input.push('\n');
    input.push_str(module);
    input.push('\n');
    for (name, bytes) in closure {
        input.push_str(name);
        input.push('\n');
        input.push_str(bytes);
        input.push('\n');
    }
    input.push_str(seeds_raw);
    mncs_model::sha256_hex(input.as_bytes())
}

/// Frontend Programs are independent of backend selection. Keep their cache
/// identity separate from the backend artifact key so a backend change can
/// reuse the exact elaborated Program without reusing an incompatible
/// executable artifact.
fn frontend_toolchain_identity(toolchain: &ToolchainIdentity) -> ToolchainIdentity {
    let mut identity = toolchain.clone();
    identity.backend_name = None;
    identity.backend_configuration = None;
    identity.target = None;
    identity
}

fn module_seeds_for(module: &str, seeds: &[HostGenericSeedRequest]) -> Vec<HostGenericSeedRequest> {
    seeds
        .iter()
        .filter(|seed| seed.module == module)
        .cloned()
        .collect()
}

fn frontend_cache_key_hex(
    toolchain: &ToolchainIdentity,
    module: &str,
    module_source: &str,
    module_seeds: &[HostGenericSeedRequest],
) -> String {
    let frontend_identity = frontend_toolchain_identity(toolchain);
    let seed_identity = serde_json::to_string(module_seeds)
        .expect("module-specific specialization seeds serialize");
    let module_source = vec![(module.to_owned(), module_source.to_owned())];
    let content_key = cache_key_hex(&frontend_identity, module, &module_source, &seed_identity);
    let domain = format!("probe-frontend-program-v2\n{content_key}");
    mncs_model::sha256_hex(domain.as_bytes())
}

fn module_source_sha256(source: &str) -> String {
    format!("sha256:{}", mncs_model::sha256_hex(source.as_bytes()))
}

fn frontend_cache_metadata(
    module: &str,
    module_source: &str,
    program: &mncs_model::Program,
    module_resolutions: &[mncs_compiler::ModuleResolution],
    closure: &[(String, String)],
) -> Option<FrontendCacheMetadata> {
    let sources: BTreeMap<&str, &str> = closure
        .iter()
        .map(|(name, source)| (name.as_str(), source.as_str()))
        .collect();
    if sources.get(module).copied() != Some(module_source) {
        return None;
    }
    let mut dependency_semantic_ids: Vec<String> = program
        .dependencies
        .iter()
        .map(|identity| identity.0.clone())
        .collect();
    dependency_semantic_ids.sort();
    if dependency_semantic_ids
        .windows(2)
        .any(|pair| pair[0] == pair[1])
    {
        return None;
    }
    let dependency_ids: BTreeSet<String> = dependency_semantic_ids.iter().cloned().collect();

    let mut resolved_modules = BTreeMap::<String, FrontendResolvedModule>::new();
    for resolution in module_resolutions {
        let module_identity = resolution.module_identity.0.clone();
        if mncs_model::module_id(&resolution.declared_module).0 != module_identity
            || !sources.contains_key(resolution.requested_module.as_str())
        {
            return None;
        }
        let row = FrontendResolvedModule {
            requested_module: resolution.requested_module.clone(),
            declared_module: resolution.declared_module.clone(),
            module_identity,
        };
        if resolved_modules
            .insert(resolution.requested_module.clone(), row.clone())
            .is_some_and(|previous| previous != row)
        {
            return None;
        }
    }
    let resolved_ids: BTreeSet<String> = resolved_modules
        .values()
        .map(|resolution| resolution.module_identity.clone())
        .collect();
    if resolved_ids != dependency_ids {
        return None;
    }

    let mut dependency_sources = Vec::with_capacity(resolved_modules.len());
    for resolved in resolved_modules.values() {
        let source = sources.get(resolved.requested_module.as_str()).copied()?;
        dependency_sources.push(FrontendDependencySource {
            module: resolved.requested_module.clone(),
            source_sha256: module_source_sha256(source),
        });
    }
    dependency_sources.sort_by(|left, right| left.module.cmp(&right.module));

    Some(FrontendCacheMetadata {
        schema: "probe-frontend-cache-metadata/1".to_owned(),
        module: module.to_owned(),
        module_source_sha256: module_source_sha256(module_source),
        dependency_semantic_ids,
        dependency_sources,
        resolved_modules: resolved_modules.into_values().collect(),
    })
}

fn frontend_cache_matches(
    metadata: Option<&FrontendCacheMetadata>,
    module: &str,
    module_source: &str,
    program: &mncs_model::Program,
    closure: &[(String, String)],
) -> bool {
    let Some(metadata) = metadata else {
        return false;
    };
    if metadata.schema != "probe-frontend-cache-metadata/1"
        || metadata.module != module
        || program.module != module
        || metadata.module_source_sha256 != module_source_sha256(module_source)
    {
        return false;
    }

    let mut program_ids: Vec<String> = program
        .dependencies
        .iter()
        .map(|identity| identity.0.clone())
        .collect();
    program_ids.sort();
    if program_ids.windows(2).any(|pair| pair[0] == pair[1])
        || program_ids != metadata.dependency_semantic_ids
    {
        return false;
    }

    let mut current_sources = BTreeMap::<&str, &str>::new();
    for (name, source) in closure {
        if current_sources
            .insert(name.as_str(), source.as_str())
            .is_some()
        {
            return false;
        }
    }
    let mut dependency_names = BTreeSet::new();
    for source in &metadata.dependency_sources {
        if !dependency_names.insert(source.module.as_str())
            || current_sources
                .get(source.module.as_str())
                .is_none_or(|current| module_source_sha256(current) != source.source_sha256)
        {
            return false;
        }
    }

    let mut resolved_names = BTreeSet::new();
    let mut resolved_ids = BTreeSet::new();
    for resolved in &metadata.resolved_modules {
        if !resolved_names.insert(resolved.requested_module.as_str())
            || mncs_model::module_id(&resolved.declared_module).0 != resolved.module_identity
            || !resolved_ids.insert(resolved.module_identity.as_str())
            || !dependency_names.contains(resolved.requested_module.as_str())
        {
            return false;
        }
    }
    resolved_names == dependency_names
        && resolved_ids
            .into_iter()
            .map(str::to_owned)
            .collect::<Vec<_>>()
            == metadata.dependency_semantic_ids
}

/// Parse one decompressed cache entry. Every failure mode is a safe
/// miss (`None`): corrupt bytes, missing identity or program, a stored
/// toolchain identity that differs from the current one, or an artifact
/// whose own identity does not validate.
#[cfg(test)]
fn parse_cache_entry(
    raw: &[u8],
    expected: &ToolchainIdentity,
    backend_name: Option<&str>,
) -> Option<(
    mncs_model::Program,
    Option<VerifiedBackendArtifact>,
    Option<FrontendCacheMetadata>,
)> {
    parse_cache_entry_reader(raw, expected, backend_name)
}

fn parse_cache_entry_reader<R: Read>(
    reader: R,
    expected: &ToolchainIdentity,
    backend_name: Option<&str>,
) -> Option<(
    mncs_model::Program,
    Option<VerifiedBackendArtifact>,
    Option<FrontendCacheMetadata>,
)> {
    if backend_name.is_none() {
        let entry: ProbeCacheProgramEntry = serde_json::from_reader(reader).ok()?;
        if &entry.identity != expected {
            return None;
        }
        return Some((entry.program, None, entry.frontend));
    }
    let entry: ProbeCacheBackendEntry = serde_json::from_reader(reader).ok()?;
    if &entry.identity != expected {
        return None;
    }
    let Some(artifact) = entry.artifact else {
        // A backend-specific entry may contain a valid frontend Program
        // whose backend compilation was interrupted. Reuse the Program and
        // compile the backend again; only a non-null artifact is reusable as
        // an executable session.
        return Some((entry.program, None, entry.frontend));
    };
    let artifact = VerifiedBackendArtifact::verify(artifact).ok()?;
    Some((entry.program, Some(artifact), entry.frontend))
}

fn short_hash(value: &str) -> &str {
    &value[..value.len().min(12)]
}

fn emit_vm_artifact_for_probe(
    compiler: &ReferenceCompiler,
    program: &mncs_model::Program,
    roots: Option<&BackendRootSelection>,
) -> Result<Value, String> {
    match roots {
        Some(roots) => {
            let exports = executable_backend_root_exports(program, roots)?;
            vm_emit::emit_vm_artifact_with_roots(compiler, program, &exports)
        }
        None => vm_emit::emit_vm_artifact(compiler, program),
    }
}

// Keep execution results typed until the JSON encoder visits them. Constructing
// a second serde_json::Value tree for a full ProjectResult can cost many GiB.
#[derive(serde::Serialize)]
#[serde(untagged)]
enum ProbeReply {
    Json(Value),
    Backend(mncs_codegen::BackendExecutionResult),
    Reference(mncs_model::ExecutionResult),
}

impl ProbeReply {
    fn observations(&self) -> (Value, Value, Value) {
        match self {
            Self::Json(value) => (
                value["steps"].clone(),
                value["status"].clone(),
                value["valid"].clone(),
            ),
            Self::Backend(result) => (json!(result.steps), json!(result.status), Value::Null),
            Self::Reference(result) => (json!(result.steps), json!(result.status), Value::Null),
        }
    }
}

enum CompactWriteTask<'a> {
    Value(&'a mncs_model::ExecutionValue),
    Sequence(&'a [mncs_model::ExecutionValue], usize),
    Fields(&'a [(String, mncs_model::ExecutionValue)], usize),
    Close(&'static [u8]),
}

fn write_compact_json<W: Write, T: serde::Serialize + ?Sized>(
    writer: &mut W,
    value: &T,
) -> io::Result<()> {
    serde_json::to_writer(writer, value).map_err(io::Error::other)
}

fn write_compact_values<W: Write>(
    writer: &mut W,
    values: &[mncs_model::ExecutionValue],
) -> io::Result<()> {
    use mncs_model::ExecutionValue;

    let mut tasks = vec![CompactWriteTask::Sequence(values, 0)];
    writer.write_all(b"[")?;
    while let Some(task) = tasks.pop() {
        match task {
            CompactWriteTask::Close(bytes) => writer.write_all(bytes)?,
            CompactWriteTask::Sequence(values, index) => {
                if index == values.len() {
                    writer.write_all(b"]")?;
                } else {
                    if index != 0 {
                        writer.write_all(b",")?;
                    }
                    tasks.push(CompactWriteTask::Sequence(values, index + 1));
                    tasks.push(CompactWriteTask::Value(&values[index]));
                }
            }
            CompactWriteTask::Fields(fields, index) => {
                if index == fields.len() {
                    writer.write_all(b"}")?;
                } else {
                    if index != 0 {
                        writer.write_all(b",")?;
                    }
                    let (name, value) = &fields[index];
                    write_compact_json(writer, name)?;
                    writer.write_all(b":")?;
                    tasks.push(CompactWriteTask::Fields(fields, index + 1));
                    tasks.push(CompactWriteTask::Value(value));
                }
            }
            CompactWriteTask::Value(value) => match value {
                ExecutionValue::Boolean { value } => write_compact_json(writer, value)?,
                ExecutionValue::Byte { value } | ExecutionValue::Integer { value, .. } => {
                    write_compact_json(writer, value)?
                }
                ExecutionValue::Sequence { values } => {
                    writer.write_all(b"[")?;
                    tasks.push(CompactWriteTask::Sequence(values, 0));
                }
                ExecutionValue::Record { fields, .. } => {
                    writer.write_all(b"{")?;
                    tasks.push(CompactWriteTask::Fields(fields, 0));
                }
                ExecutionValue::Finite {
                    discriminant,
                    payload,
                    ..
                } => {
                    writer.write_all(b"{\"$v\":")?;
                    write_compact_json(writer, discriminant)?;
                    writer.write_all(b",\"$p\":{")?;
                    if payload.is_empty() {
                        writer.write_all(b"}}")?;
                    } else {
                        tasks.push(CompactWriteTask::Close(b"}"));
                        tasks.push(CompactWriteTask::Fields(payload, 0));
                    }
                }
                ExecutionValue::Vector { values } => {
                    writer.write_all(b"{\"vector\":{\"values\":[")?;
                    if values.is_empty() {
                        writer.write_all(b"]}}")?;
                    } else {
                        tasks.push(CompactWriteTask::Close(b"}}"));
                        tasks.push(CompactWriteTask::Sequence(values, 0));
                    }
                }
                // These variants have shallow, fixed model representations;
                // only recursive aggregate traversal needs the explicit stack.
                ExecutionValue::Float { .. } | ExecutionValue::Mask { .. } => {
                    write_compact_json(writer, value)?
                }
            },
        }
    }
    Ok(())
}

fn write_compact_key<W: Write>(writer: &mut W, name: &str, first: &mut bool) -> io::Result<()> {
    if !*first {
        writer.write_all(b",")?;
    }
    *first = false;
    write_compact_json(writer, name)?;
    writer.write_all(b":")
}

fn write_compact_probe_reply<W: Write>(writer: &mut W, reply: &ProbeReply) -> io::Result<()> {
    match reply {
        ProbeReply::Json(value) => write_compact_json(writer, value),
        ProbeReply::Backend(result) => {
            writer.write_all(b"{")?;
            let mut first = true;
            write_compact_key(writer, "schema_version", &mut first)?;
            write_compact_json(writer, &result.schema_version)?;
            write_compact_key(writer, "status", &mut first)?;
            write_compact_json(writer, &result.status)?;
            write_compact_key(writer, "target", &mut first)?;
            write_compact_json(writer, &result.target)?;
            write_compact_key(writer, "backend", &mut first)?;
            write_compact_json(writer, &result.backend)?;
            write_compact_key(writer, "artifact_identity", &mut first)?;
            write_compact_json(writer, &result.artifact_identity)?;
            write_compact_key(writer, "artifact_sha256", &mut first)?;
            write_compact_json(writer, &result.artifact_sha256)?;
            write_compact_key(writer, "returned", &mut first)?;
            write_compact_values(writer, &result.returned)?;
            write_compact_key(writer, "steps", &mut first)?;
            write_compact_json(writer, &result.steps)?;
            write_compact_key(writer, "effects", &mut first)?;
            write_compact_json(writer, &result.effects)?;
            write_compact_key(writer, "failure", &mut first)?;
            write_compact_json(writer, &result.failure)?;
            write_compact_key(writer, "value_encoding", &mut first)?;
            write_compact_json(writer, "compact")?;
            writer.write_all(b"}")
        }
        ProbeReply::Reference(result) => {
            writer.write_all(b"{")?;
            let mut first = true;
            write_compact_key(writer, "schema_version", &mut first)?;
            write_compact_json(writer, &result.schema_version)?;
            write_compact_key(writer, "status", &mut first)?;
            write_compact_json(writer, &result.status)?;
            write_compact_key(writer, "target", &mut first)?;
            write_compact_json(writer, &result.target)?;
            write_compact_key(writer, "program_identity", &mut first)?;
            write_compact_json(writer, &result.program_identity)?;
            write_compact_key(writer, "program_fingerprint", &mut first)?;
            write_compact_json(writer, &result.program_fingerprint)?;
            write_compact_key(writer, "function_identity", &mut first)?;
            write_compact_json(writer, &result.function_identity)?;
            write_compact_key(writer, "returned", &mut first)?;
            write_compact_values(writer, &result.returned)?;
            write_compact_key(writer, "steps", &mut first)?;
            write_compact_json(writer, &result.steps)?;
            write_compact_key(writer, "failure", &mut first)?;
            write_compact_json(writer, &result.failure)?;
            write_compact_key(writer, "trace", &mut first)?;
            write_compact_json(writer, &result.trace)?;
            write_compact_key(writer, "trace_truncated", &mut first)?;
            write_compact_json(writer, &result.trace_truncated)?;
            write_compact_key(writer, "effects", &mut first)?;
            write_compact_json(writer, &result.effects)?;
            write_compact_key(writer, "value_encoding", &mut first)?;
            write_compact_json(writer, "compact")?;
            writer.write_all(b"}")
        }
    }
}

fn write_probe_reply(output: ProbeReply, compact_response: bool, request_kind: &str) {
    let write_started = Instant::now();
    trace_event(json!({
        "event": "phase_begin",
        "phase": "response_write",
        "request_kind": request_kind,
        "compact_response": compact_response
    }));
    let stdout = io::stdout();
    let mut writer = CountingWriter::new(BufWriter::with_capacity(256 * 1024, stdout.lock()));
    if compact_response {
        write_compact_probe_reply(&mut writer, &output).unwrap();
    } else {
        serde_json::to_writer(&mut writer, &output).unwrap();
    }
    drop(output);
    writer.write_all(b"\n").unwrap();
    writer.flush().unwrap();
    let response_bytes = writer.bytes_written();
    drop(writer);
    trace_phase(
        "response_write",
        write_started,
        json!({
            "request_kind": request_kind,
            "response_bytes": response_bytes,
            "compact_response": compact_response
        }),
    );
}

struct DecodedProbeRequest {
    input: Value,
    request_bytes: usize,
    compact_response: bool,
    request_kind: &'static str,
    request_module: Option<String>,
    request_function: Option<String>,
    request_step_budget: Option<u64>,
}

fn decode_probe_request(line: String) -> DecodedProbeRequest {
    let request_bytes = line.len();
    let parse_started = Instant::now();
    trace_event(json!({
        "event": "phase_begin",
        "phase": "request_json_decode",
        "request_bytes": request_bytes
    }));
    let mut deserializer = serde_json::Deserializer::from_str(&line);
    deserializer.disable_recursion_limit();
    let input: Value = serde::de::Deserialize::deserialize(&mut deserializer).unwrap();
    drop(line);
    let compact_response = input
        .get("compact_response")
        .and_then(Value::as_bool)
        .unwrap_or_else(compact_response_env_enabled);
    let request_kind = if input.get("execution_status").is_some() {
        "execution_status"
    } else if input.get("record_types").is_some() {
        "record_types"
    } else if input.get("project_oracle").is_some() {
        "project_oracle"
    } else if input.get("compile_application").is_some() {
        "compile_application"
    } else if input.get("emit_vm_artifact").is_some() {
        "emit_vm_artifact"
    } else if input.get("elaborate").is_some() {
        "elaborate"
    } else if input.get("ssa").is_some() {
        "ssa_oracle"
    } else {
        "mncs_function_execution"
    };
    let request_module = input
        .get("target")
        .and_then(|target| target.get("module"))
        .and_then(Value::as_str)
        .map(str::to_owned);
    let request_function = input
        .get("target")
        .and_then(|target| target.get("function"))
        .and_then(Value::as_str)
        .map(str::to_owned);
    let request_step_budget = input.get("step_budget").and_then(Value::as_u64);
    trace_phase(
        "request_json_decode",
        parse_started,
        json!({
            "request_kind": request_kind,
            "request_bytes": request_bytes,
            "target_module": request_module,
            "target_function": request_function
        }),
    );
    DecodedProbeRequest {
        input,
        request_bytes,
        compact_response,
        request_kind,
        request_module,
        request_function,
        request_step_budget,
    }
}

fn decode_hex_nibble(byte: u8) -> u8 {
    match byte {
        b'0'..=b'9' => byte - b'0',
        b'a'..=b'f' => byte - b'a' + 10,
        b'A'..=b'F' => byte - b'A' + 10,
        _ => panic!("invalid hex nibble byte {byte} in sequence_hex"),
    }
}

fn decode_hex_byte_sequence(hex: &str) -> mncs_model::ExecutionValue {
    let raw = hex.as_bytes();
    assert!(raw.len() % 2 == 0, "sequence_hex length must be even");
    let mut values = Vec::with_capacity(raw.len() / 2);
    for pair in raw.chunks_exact(2) {
        let byte = (decode_hex_nibble(pair[0]) << 4) | decode_hex_nibble(pair[1]);
        values.push(mncs_model::ExecutionValue::Byte {
            value: byte as i128,
        });
    }
    mncs_model::ExecutionValue::Sequence {
        values: std::sync::Arc::new(values),
    }
}

fn decode_execution_value(val: Value) -> mncs_model::ExecutionValue {
    if let Value::Object(mut obj) = val {
        if obj.len() == 1 {
            if let Some(Value::String(hex)) = obj.get("sequence_hex") {
                return decode_hex_byte_sequence(hex);
            }
            if obj.contains_key("sequence") {
                if let Some(Value::Object(mut seq_obj)) = obj.remove("sequence") {
                    if let Some(Value::Array(items)) = seq_obj.remove("values") {
                        let decoded = items.into_iter().map(decode_execution_value).collect();
                        return mncs_model::ExecutionValue::Sequence {
                            values: std::sync::Arc::new(decoded),
                        };
                    }
                }
                panic!("malformed sequence ExecutionValue object");
            }
            if obj.contains_key("record") {
                if let Some(Value::Object(mut rec_obj)) = obj.remove("record") {
                    if let (
                        Some(Value::String(type_id)),
                        Some(Value::String(name)),
                        Some(Value::Array(fields)),
                    ) = (
                        rec_obj.remove("type_identity"),
                        rec_obj.remove("name"),
                        rec_obj.remove("fields"),
                    ) {
                        let decoded_fields = fields
                            .into_iter()
                            .map(|pair| match pair {
                                Value::Array(mut kv) if kv.len() == 2 => {
                                    let val = kv.pop().unwrap();
                                    let key = match kv.pop().unwrap() {
                                        Value::String(k) => k,
                                        other => panic!("non-string record field key: {other:?}"),
                                    };
                                    (key, decode_execution_value(val))
                                }
                                other => panic!("malformed record field pair: {other:?}"),
                            })
                            .collect();
                        return mncs_model::ExecutionValue::Record {
                            type_identity: SemanticId(type_id),
                            name,
                            fields: std::sync::Arc::new(decoded_fields),
                        };
                    }
                }
                panic!("malformed record ExecutionValue object");
            }
        }
        return serde_json::from_value(Value::Object(obj)).unwrap();
    }
    serde_json::from_value(val).unwrap()
}

fn decode_execution_request(mut input: Value) -> ExecutionRequest {
    let args_val = input
        .as_object_mut()
        .and_then(|obj| obj.insert("arguments".to_owned(), Value::Array(Vec::new())))
        .unwrap_or_else(|| panic!("execution request missing arguments"));
    let mut request: ExecutionRequest = serde_json::from_value(input).unwrap();
    let Value::Array(raw_args) = args_val else {
        panic!("execution request arguments must be an array");
    };
    request.arguments = raw_args.into_iter().map(decode_execution_value).collect();
    request
}

// Every admitted Cranelift artifact requires a retained worker, even
// when the caller selected the whole closure by omitting a module list.
fn check_cranelift_retention(
    requested: Option<&[String]>,
    retained: &BTreeMap<String, bool>,
) -> Result<(), Value> {
    for module in requested.unwrap_or_default().iter().chain(retained.keys()) {
        let reason = match retained.get(module) {
            Some(true) => continue,
            Some(false) => "one_shot_fallback",
            None => "module_not_loaded",
        };
        return Err(json!({
            "schema_version": "mncs.compiler.probe-admission/1",
            "status": "error",
            "backend": "cranelift",
            "module": module,
            "reason": reason,
        }));
    }
    Ok(())
}

#[test]
fn cranelift_selection_requires_each_requested_worker() {
    let names = ["project".to_owned(), "ssa".to_owned()];
    let mut workers = BTreeMap::from([(names[0].clone(), true)]);
    let missing = check_cranelift_retention(Some(&names), &workers).unwrap_err();
    assert_eq!(missing["module"], "ssa");
    assert_eq!(missing["reason"], "module_not_loaded");
    workers.insert(names[1].clone(), false);
    let fallback = check_cranelift_retention(Some(&names), &workers).unwrap_err();
    assert_eq!(fallback["module"], "ssa");
    assert_eq!(fallback["reason"], "one_shot_fallback");
    workers.insert(names[1].clone(), true);
    check_cranelift_retention(Some(&names), &workers).unwrap();
}

#[test]
fn implicit_cranelift_selection_rejects_a_degraded_worker() {
    let workers = BTreeMap::from([("project".to_owned(), true), ("ssa".to_owned(), false)]);
    let expected = json!({
        "schema_version": "mncs.compiler.probe-admission/1",
        "status": "error",
        "backend": "cranelift",
        "module": "ssa",
        "reason": "one_shot_fallback",
    });
    assert_eq!(
        check_cranelift_retention(None, &workers),
        Err(expected.clone())
    );
    let selected = ["project".to_owned()];
    assert_eq!(
        check_cranelift_retention(Some(&selected), &workers),
        Err(expected)
    );
    assert!(check_cranelift_retention(None, &BTreeMap::from([("ssa".to_owned(), true)])).is_ok());
}

fn reject_admission(error: Value) -> ! {
    trace_event(error.clone());
    eprintln!("{error}");
    std::process::exit(2);
}

fn main() {
    // CP-0030: Ensure Cranelift session worker threads receive a bounded 16 MiB
    // stack by default unless explicitly overridden by the caller.
    if std::env::var_os("RUST_MIN_STACK").is_none() {
        std::env::set_var("RUST_MIN_STACK", "16777216");
    }
    if std::env::args().skip(1).eq(["--cache-maintain"]) {
        let directory = std::env::var("MNCS_PROBE_CACHE_DIR").unwrap_or_default();
        if directory.is_empty() {
            eprintln!("--cache-maintain requires an explicitly selected MNCS_PROBE_CACHE_DIR");
            std::process::exit(2);
        }
        match cache_retention::maintain(std::path::Path::new(&directory)) {
            Ok(()) => println!("{}", json!({"schema_version":"mncs.compiler.probe-cache-maintenance/1", "status":"complete", "directory":directory})),
            Err(error) => {
                eprintln!("probe cache maintenance: {error}");
                std::process::exit(2);
            }
        }
        return;
    }
    if std::env::args().any(|arg| arg == "--producer-info") {
        println!("{}", provider::producer());
        return;
    }
    if let Some(path) =
        std::env::args().find_map(|arg| arg.strip_prefix("--provider-request=").map(str::to_owned))
    {
        match provider::run(&path) {
            Ok(value) => println!("{}", value),
            Err(error) => {
                eprintln!("compiler provider: {error}");
                std::process::exit(2);
            }
        }
        return;
    }
    let t_start = std::time::Instant::now();
    trace_event(json!({
        "event": "probe_start",
        "backend": std::env::var("MNCS_PROBE_BACKEND").ok(),
        "pid": std::process::id()
    }));
    // `MNCS_PROBE_MODULES` optionally narrows the elaborated module set
    // (comma-separated leaf names). By default it loads the shared frontend
    // and declaration core; focused suites load only their affected closure.
    // Each excluded module still needs current-pin verification before parity
    // can be claimed.
    let wanted: Option<Vec<String>> = std::env::var("MNCS_PROBE_MODULES").ok().map(|raw| {
        raw.split(',')
            .map(|part| part.trim().to_owned())
            .filter(|part| !part.is_empty())
            .collect()
    });
    // Keep the resolver closure loaded, but elaborate only the Program a
    // focused execution suite actually calls.
    let execution_modules: Option<Vec<String>> = std::env::var("MNCS_PROBE_EXECUTION_MODULES")
        .ok()
        .map(|raw| {
            raw.split(',')
                .map(|part| part.trim().to_owned())
                .filter(|part| !part.is_empty())
                .collect()
        });
    let generic_seeds: Vec<HostGenericSeedRequest> = std::env::var("MNCS_PROBE_GENERIC_SEEDS")
        .ok()
        .map(|raw| serde_json::from_str(&raw).expect("valid MNCS_PROBE_GENERIC_SEEDS JSON"))
        .unwrap_or_default();
    // The flow slice is optional so historical frontend/declaration probes
    // do not pay to elaborate its current CFG consumer unless requested.
    // This loader extension and the SSA oracle below stay only until the
    // canonical compiler test runner can make the same native-vs-Rust check
    // without this adapter; then both paths can be retired.
    let include_flow = wanted.as_ref().is_some_and(|names| {
        names
            .iter()
            .any(|name| matches!(name.as_str(), "flow" | "ssa" | "project"))
    });
    let source_resolution_started = Instant::now();
    let mut sources = Sources(BTreeMap::new());
    let mut loaded_source_bytes = 0usize;
    for file in [
        "source", "lexer", "parser", "kernel", "decl_lex", "segment", "decl", "decl_prove", "flow", "ssa", "project",
    ] {
        if matches!(file, "flow" | "ssa" | "project") && !include_flow {
            continue;
        }
        if let Some(names) = &wanted {
            if !names.iter().any(|name| name == file) {
                continue;
            }
        }
        let text = std::fs::read_to_string(format!("src/compiler/{file}.mncs")).unwrap();
        loaded_source_bytes += text.len();
        sources
            .0
            .insert(format!("mncs.compiler.{file}.v1"), envelope(text));
    }
    let library_sources = load_probe_library_modules(&mut sources, &mut loaded_source_bytes);
    trace_phase(
        "source_resolution",
        source_resolution_started,
        json!({"module_count": sources.0.len(), "source_bytes": loaded_source_bytes}),
    );
    let backend_name = std::env::var("MNCS_PROBE_BACKEND").ok();
    let backend_roots =
        parse_backend_root_selection(std::env::var("MNCS_PROBE_BACKEND_ROOTS").ok())
            .unwrap_or_else(|error| panic!("invalid MNCS_PROBE_BACKEND_ROOTS: {error}"));
    if backend_roots.is_some() && backend_name.is_none() {
        panic!("MNCS_PROBE_BACKEND_ROOTS requires MNCS_PROBE_BACKEND");
    }
    // Content-addressed readiness cache: backend artifacts retain their
    // existing backend-specific key, while frontend Programs also have a
    // backend-independent key over the Stage-0/compiler identity, resolver
    // source closure, module, and that module's specialization seeds. A
    // Program hit skips elaboration; it never admits an artifact from a
    // different backend. Unset MNCS_PROBE_CACHE_DIR disables the cache.
    let cache_dir = std::env::var("MNCS_PROBE_CACHE_DIR")
        .ok()
        .filter(|dir| !dir.is_empty());
    let seeds_raw = std::env::var("MNCS_PROBE_GENERIC_SEEDS").unwrap_or_default();
    // Gathered once: Stage-0 pin/provision/tree reads plus one rustc
    // version probe. Skipped entirely when the cache is disabled.
    let toolchain = cache_dir.as_ref().map(|_| {
        let started = Instant::now();
        let identity_root = std::env::var_os("MNCS_PROBE_TOOLCHAIN_IDENTITY_ROOT")
            .map(std::path::PathBuf::from)
            .unwrap_or_else(|| std::path::PathBuf::from("."));
        let identity = gather_toolchain_identity(
            backend_name.as_deref(),
            &identity_root.join("mncs-language.lock.json"),
            &identity_root.join(".bootstrap"),
        );
        trace_phase(
            "toolchain_identity",
            started,
            json!({
                "backend": backend_name,
                "stage0_revision": identity.provisioned_revision,
                "lock_revision": identity.lock_revision,
                "identity_root": identity_root,
                "cache_enabled": true
            }),
        );
        identity
    });
    let frontend_identity = toolchain.as_ref().map(frontend_toolchain_identity);
    // Loaded closure as (name, bytes) pairs, read once (the envelopes
    // already hold the leaves but do not lend the text back).
    let closure_started = Instant::now();
    let mut closure: Vec<(String, String)> = [
        "source", "lexer", "parser", "kernel", "decl_lex", "segment", "decl", "decl_prove", "flow", "ssa", "project",
    ]
    .into_iter()
    .filter_map(|file| {
        let name = format!("mncs.compiler.{file}.v1");
        sources.0.contains_key(&name).then(|| {
            let text = std::fs::read_to_string(format!("src/compiler/{file}.mncs")).unwrap();
            (name, text)
        })
    })
    .collect();
    closure.extend(library_sources);
    closure.sort_by(|left, right| left.0.cmp(&right.0));
    trace_phase(
        "dependency_closure_resolution",
        closure_started,
        json!({
            "module_count": closure.len(),
            "source_bytes": closure.iter().map(|(_, source)| source.len()).sum::<usize>()
        }),
    );
    let mut cache_hits = 0u32;
    let mut cache_misses = 0u32;
    let mut backend_artifact_cache_hits = 0u32;
    let mut frontend_program_cache_hits = 0u32;
    let cache_key = |module: &str| -> String {
        let base = cache_key_hex(
            toolchain
                .as_ref()
                .expect("toolchain identity is gathered whenever the cache is enabled"),
            module,
            &closure,
            &seeds_raw,
        );
        backend_roots
            .as_ref()
            .map(|selection| backend_root_cache_key(&base, selection))
            .unwrap_or(base)
    };
    let frontend_cache_key = |module: &str, module_seeds: &[HostGenericSeedRequest]| -> String {
        let module_source = closure
            .iter()
            .find(|(name, _)| name == module)
            .map(|(_, source)| source.as_str())
            .expect("every elaborated module belongs to the loaded source closure");
        frontend_cache_key_hex(
            frontend_identity
                .as_ref()
                .expect("frontend identity is gathered whenever the cache is enabled"),
            module,
            module_source,
            module_seeds,
        )
    };
    // Entries are gzip-compressed JSON
    // (`{identity, program, artifact|null}`) via the system gzip:
    // payloads shrink ~25x (hundreds of MB to tens) with no new
    // dependencies. Any compression failure degrades to a miss, never
    // an error.
    let cache_load = |key: &str,
                      suffix: &str,
                      identity: &ToolchainIdentity,
                      expected_backend: Option<&str>|
     -> Option<(
        mncs_model::Program,
        Option<VerifiedBackendArtifact>,
        Option<FrontendCacheMetadata>,
    )> {
        let dir = cache_dir.as_ref()?;
        let _cache_lease = cache_retention::read_lease(dir)?;
        let path = format!("{dir}/{key}{suffix}");
        let started = Instant::now();
        let mut gzip = std::process::Command::new("gzip")
            .args(["-dc", &path])
            .stdout(std::process::Stdio::piped())
            .stderr(std::process::Stdio::null())
            .spawn()
            .ok()?;
        let gzip_pid = gzip.id();
        trace_event(json!({
            "event": "phase_begin",
            "phase": "artifact_cache_gzip_read",
            "cache_key": key,
            "cache_file_suffix": suffix,
            "gzip_pid": gzip_pid
        }));
        let reader = gzip.stdout.take()?;
        let reader = BufReader::with_capacity(1024 * 1024, reader);
        let parsed = parse_cache_entry_reader(reader, identity, expected_backend);
        let status = gzip.wait().ok()?;
        trace_phase(
            "artifact_cache_gzip_read",
            started,
            json!({
                "cache_key": key,
                "cache_file_suffix": suffix,
                "gzip_pid": gzip_pid,
                "exit_code": status.code(),
                "success": status.success(),
                "compressed_bytes": std::fs::metadata(&path).map(|metadata| metadata.len()).ok()
            }),
        );
        if status.success() {
            if parsed.is_some() { cache_retention::touch(&path); }
            parsed
        } else {
            None
        }
    };
    let cache_store = |key: &str,
                       suffix: &str,
                       identity: &ToolchainIdentity,
                       program: &mncs_model::Program,
                       artifact: Option<&mncs_model::BackendArtifact>,
                       frontend: Option<&FrontendCacheMetadata>| {
        let Some(dir) = cache_dir.as_ref() else {
            return;
        };
        if std::fs::create_dir_all(dir).is_err() {
            return;
        }
        let unique_suffix = format!(
            "{}.{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos()
        );
        let compressed_tmp = format!("{dir}/{key}.{unique_suffix}.json.gz.tmp");
        let encode_started = Instant::now();
        trace_event(json!({
            "event": "phase_begin",
            "phase": "artifact_cache_encode",
            "cache_key": key,
            "cache_file_suffix": suffix,
            "artifact_present": artifact.is_some(),
            "encoding": "streamed_to_gzip"
        }));
        let gzip_started = Instant::now();
        let compressed_file = match File::create(&compressed_tmp) {
            Ok(file) => file,
            Err(error) => {
                trace_phase(
                    "artifact_cache_encode",
                    encode_started,
                    json!({"cache_key": key, "success": false, "error": error.to_string()}),
                );
                trace_phase(
                    "artifact_cache_gzip_write",
                    gzip_started,
                    json!({"cache_key": key, "success": false, "error": error.to_string()}),
                );
                return;
            }
        };
        let mut gzip = match std::process::Command::new("gzip")
            .args(["-n", "-c"])
            .stdin(std::process::Stdio::piped())
            .stdout(std::process::Stdio::from(compressed_file))
            .stderr(std::process::Stdio::null())
            .spawn()
        {
            Ok(child) => child,
            Err(error) => {
                let _ = std::fs::remove_file(&compressed_tmp);
                trace_phase(
                    "artifact_cache_encode",
                    encode_started,
                    json!({"cache_key": key, "success": false, "error": error.to_string()}),
                );
                trace_phase(
                    "artifact_cache_gzip_write",
                    gzip_started,
                    json!({"cache_key": key, "success": false, "error": error.to_string()}),
                );
                return;
            }
        };
        let gzip_pid = gzip.id();
        trace_event(json!({
            "event": "phase_begin",
            "phase": "artifact_cache_gzip_write",
            "cache_key": key,
            "gzip_pid": gzip_pid
        }));

        let Some(gzip_stdin) = gzip.stdin.take() else {
            let _ = gzip.kill();
            let _ = gzip.wait();
            let _ = std::fs::remove_file(&compressed_tmp);
            trace_phase(
                "artifact_cache_encode",
                encode_started,
                json!({"cache_key": key, "success": false, "error": "gzip stdin was unavailable"}),
            );
            trace_phase(
                "artifact_cache_gzip_write",
                gzip_started,
                json!({"cache_key": key, "success": false, "gzip_pid": gzip_pid}),
            );
            return;
        };
        let buffered_gzip_stdin = BufWriter::with_capacity(64 * 1024, gzip_stdin);
        let mut writer = CountingWriter::new(buffered_gzip_stdin);
        let encode_result = serde_json::to_writer(
            &mut writer,
            &ProbeCacheEntry {
                identity,
                program,
                artifact,
                frontend,
            },
        )
        .map_err(|error| io::Error::new(io::ErrorKind::Other, error))
        .and_then(|()| writer.flush());
        let encoded_bytes = writer.bytes_written();
        drop(writer);
        trace_phase(
            "artifact_cache_encode",
            encode_started,
            json!({
                "cache_key": key,
                "success": encode_result.is_ok(),
                "encoding": "streamed_to_gzip",
                "uncompressed_bytes": encoded_bytes,
                "error": encode_result.as_ref().err().map(ToString::to_string)
            }),
        );
        let status = gzip.wait();
        let compressed_bytes = std::fs::metadata(&compressed_tmp)
            .map(|metadata| metadata.len())
            .ok();
        if encode_result.is_err() {
            let _ = std::fs::remove_file(&compressed_tmp);
            trace_phase(
                "artifact_cache_gzip_write",
                gzip_started,
                json!({
                    "cache_key": key,
                    "success": false,
                    "gzip_pid": gzip_pid,
                    "encoding_error": encode_result.err().map(|error| error.to_string())
                }),
            );
            return;
        }
        let status = match status {
            Ok(status) if status.success() => status,
            Ok(status) => {
                let _ = std::fs::remove_file(&compressed_tmp);
                trace_phase(
                    "artifact_cache_gzip_write",
                    gzip_started,
                    json!({
                        "cache_key": key,
                        "success": false,
                        "gzip_pid": gzip_pid,
                        "exit_code": status.code()
                    }),
                );
                return;
            }
            Err(error) => {
                let _ = std::fs::remove_file(&compressed_tmp);
                trace_phase(
                    "artifact_cache_gzip_write",
                    gzip_started,
                    json!({
                        "cache_key": key,
                        "success": false,
                        "gzip_pid": gzip_pid,
                        "error": error.to_string()
                    }),
                );
                return;
            }
        };
        let stored = compressed_bytes.is_some()
            && cache_retention::publish(dir, &compressed_tmp, &format!("{dir}/{key}{suffix}"));
        if !stored {
            let _ = std::fs::remove_file(&compressed_tmp);
        }
        trace_phase(
            "artifact_cache_gzip_write",
            gzip_started,
            json!({
                "cache_key": key,
                "cache_file_suffix": suffix,
                "success": stored,
                "gzip_pid": gzip_pid,
                "exit_code": status.code(),
                "uncompressed_bytes": encoded_bytes,
                "compressed_bytes": compressed_bytes,
                "encoding": "streamed_to_gzip",
                "overlaps_encode": true
            }),
        );
    };
    let mut programs = BTreeMap::new();
    let mut cached_artifacts: BTreeMap<String, VerifiedBackendArtifact> = BTreeMap::new();
    for (name, source) in &sources.0 {
        if execution_modules
            .as_ref()
            .is_some_and(|modules| !modules.iter().any(|module| module == name))
        {
            continue;
        }
        let module_seeds = module_seeds_for(name, &generic_seeds);
        let module_source = closure
            .iter()
            .find(|(source_name, _)| source_name == name)
            .map(|(_, source)| source.as_str())
            .expect("every elaborated module belongs to the loaded source closure");
        if cache_dir.is_some() {
            let key = cache_key(name);
            let identity = toolchain
                .as_ref()
                .expect("toolchain identity is gathered whenever the cache is enabled");

            // Preserve the existing backend-specific cache key so prior
            // artifacts remain reusable without weakening their identity.
            if backend_name.is_some() {
                let cache_started = Instant::now();
                trace_event(json!({
                    "event": "phase_begin",
                    "phase": "artifact_cache_read_decode",
                    "module": name,
                    "cache_key": key,
                    "cache_file_suffix": ".json.gz"
                }));
                let cached = cache_load(&key, ".json.gz", identity, backend_name.as_deref());
                trace_phase(
                    "artifact_cache_read_decode",
                    cache_started,
                    json!({
                        "module": name,
                        "cache_key": key,
                        "decoded": cached.is_some(),
                        "usable": cached.is_some()
                    }),
                );
                if let Some((program, artifact, _frontend)) = cached {
                    cache_hits += 1;
                    backend_artifact_cache_hits += u32::from(artifact.is_some());
                    let (program, migrate_root_cache) = if let Some(selection) = &backend_roots {
                        let projection = backend_program_projection(program, selection)
                            .unwrap_or_else(|error| {
                                panic!("cached backend root closure for {name}: {error}")
                            });
                        trace_event(json!({
                            "event": "backend_root_closure",
                            "module": name,
                            "cache_hit": true,
                            "roots": &projection.root_function_identities,
                            "selected_function_count": projection.included_function_identities.len(),
                            "body_function_count": projection.body_function_count,
                            "original_function_count": projection.original_function_count,
                            "retained_specialization_count": projection.retained_specialization_count
                        }));
                        eprintln!(
                            "mncs-stage0-probe backend_function_selection module={name} selected={} bodies={} total={} roots={:?} cache_hit=true",
                            projection.included_function_identities.len(),
                            projection.body_function_count,
                            projection.original_function_count,
                            projection.root_function_identities
                        );
                        let migrate = projection.original_function_count
                            > projection.included_function_identities.len();
                        (projection.program, migrate)
                    } else {
                        (program, false)
                    };
                    if migrate_root_cache {
                        if let Some(artifact) = &artifact {
                            // Migrate an older root-cache entry that retained
                            // the full frontend Program. The separately keyed
                            // frontend cache still owns that complete value.
                            cache_store(
                                &key,
                                ".json.gz",
                                identity,
                                &program,
                                Some(artifact.artifact()),
                                None,
                            );
                        }
                    }
                    let frontend_key = frontend_cache_key(name, &module_seeds);
                    let frontend_path = format!(
                        "{}/{frontend_key}.program.json.gz",
                        cache_dir.as_ref().unwrap()
                    );
                    if backend_roots.is_none() && !std::path::Path::new(&frontend_path).is_file() {
                        cache_store(
                            &frontend_key,
                            ".program.json.gz",
                            frontend_identity.as_ref().unwrap(),
                            &program,
                            None,
                            None,
                        );
                    }
                    if let Some(artifact) = artifact {
                        cached_artifacts.insert(name.clone(), artifact);
                    }
                    programs.insert(name.clone(), program);
                    continue;
                }
            }

            // A frontend Program key binds the Stage-0/compiler identity,
            // this module's exact source, and its specialization seeds. Its
            // metadata validates every resolved dependency source before
            // reuse. Backend configuration affects the executable artifact
            // but cannot affect frontend elaboration.
            let frontend_key = frontend_cache_key(name, &module_seeds);
            let frontend_identity = frontend_identity.as_ref().unwrap();
            let frontend_started = Instant::now();
            trace_event(json!({
                "event": "phase_begin",
                "phase": "frontend_program_cache_read_decode",
                "module": name,
                "cache_key": frontend_key,
                "cache_file_suffix": ".program.json.gz"
            }));
            let mut cached_program =
                cache_load(&frontend_key, ".program.json.gz", frontend_identity, None).and_then(
                    |(program, artifact, metadata)| {
                        if artifact.is_some()
                            || !frontend_cache_matches(
                                metadata.as_ref(),
                                name,
                                module_source,
                                &program,
                                &closure,
                            )
                        {
                            None
                        } else {
                            Some(program)
                        }
                    },
                );
            // A legacy full-closure entry remains safe to read once because
            // its key binds every loaded source. It cannot become a
            // dependency-scoped hit until a fresh compilation records the
            // exact resolved module identities.
            if cached_program.is_none() {
                let legacy_key = cache_key_hex(frontend_identity, name, &closure, &seeds_raw);
                if let Some((program, _, _)) =
                    cache_load(&legacy_key, ".json.gz", frontend_identity, None)
                {
                    cache_store(
                        &frontend_key,
                        ".program.json.gz",
                        frontend_identity,
                        &program,
                        None,
                        None,
                    );
                    cached_program = Some(program);
                }
            }
            trace_phase(
                "frontend_program_cache_read_decode",
                frontend_started,
                json!({
                    "module": name,
                    "cache_key": frontend_key,
                    "decoded": cached_program.is_some(),
                    "usable": cached_program.is_some()
                }),
            );
            if let Some(program) = cached_program {
                cache_hits += 1;
                frontend_program_cache_hits += 1;
                programs.insert(name.clone(), program);
                continue;
            }
            cache_misses += 1;
        }
        trace_event(json!({
            "event": "phase_begin",
            "phase": "stage0_frontend_elaboration_specialization",
            "module": name,
            "specialization_seeds": module_seeds.iter().map(|seed| {
                json!({"function": seed.function, "type_arguments": seed.type_arguments})
            }).collect::<Vec<_>>()
        }));
        let frontend_started = Instant::now();
        let result = ReferenceCompiler::default().front_end_with_resolver_and_seeds(
            source.clone(),
            &sources,
            &module_seeds,
        );
        let frontend_valid = result.is_valid();
        trace_phase(
            "stage0_frontend_elaboration_specialization",
            frontend_started,
            json!({
                "module": name,
                "specialization_seed_count": module_seeds.len(),
                "valid": frontend_valid,
                "module_resolution_count": result.module_resolutions.len(),
                "program_function_count": result.program.as_ref().map(|program| program.functions.len()),
                "diagnostic_count": result.diagnostics.len()
            }),
        );
        assert!(frontend_valid, "{name}: {:?}", result.diagnostics);
        let program = result.program.unwrap();
        if cache_dir.is_some() {
            // Preserve the frontend result before backend compilation under
            // a backend-independent identity. An interrupted backend compile
            // or a later backend selection can reuse this exact Program.
            let frontend_key = frontend_cache_key(name, &module_seeds);
            let frontend_metadata = frontend_cache_metadata(
                name,
                module_source,
                &program,
                &result.module_resolutions,
                &closure,
            );
            cache_store(
                &frontend_key,
                ".program.json.gz",
                frontend_identity.as_ref().unwrap(),
                &program,
                None,
                frontend_metadata.as_ref(),
            );
        }
        programs.insert(name.clone(), program);
    }
    // Optional development path: compile the exact loaded reference Program
    // once, retain its backend session, then answer the same requests through
    // that executable artifact. The ordinary interpreter remains available
    // as the independent comparison path.
    let mut backend_artifacts = BTreeMap::new();
    if let Some(backend) = backend_name.as_deref() {
        let compiler = ReferenceCompiler::default();
        let input_programs = std::mem::take(&mut programs);
        for (name, program) in input_programs {
            if let Some(artifact) = cached_artifacts.remove(&name) {
                trace_event(json!({
                    "event": "artifact_reuse",
                    "phase": "backend_compile",
                    "module": name,
                    "source": "content_addressed_cache"
                }));
                programs.insert(name.clone(), program);
                backend_artifacts.insert(name, artifact);
                continue;
            }

            let artifact = if let Some(selection) = &backend_roots {
                let projection = backend_program_projection(program, selection)
                    .unwrap_or_else(|error| panic!("backend root closure for {name}: {error}"));
                trace_event(json!({
                    "event": "backend_root_closure",
                    "module": name,
                    "cache_hit": false,
                    "roots": &projection.root_function_identities,
                    "selected_function_count": projection.included_function_identities.len(),
                    "body_function_count": projection.body_function_count,
                    "original_function_count": projection.original_function_count,
                    "retained_specialization_count": projection.retained_specialization_count
                }));
                eprintln!(
                    "mncs-stage0-probe backend_function_selection module={name} selected={} bodies={} total={} roots={:?} cache_hit=false",
                    projection.included_function_identities.len(),
                    projection.body_function_count,
                    projection.original_function_count,
                    projection.root_function_identities
                );
                let artifact =
                    compile_backend_program(&compiler, backend, &name, &projection.program);
                if cache_dir.is_some() {
                    cache_store(
                        &cache_key(&name),
                        ".json.gz",
                        toolchain.as_ref().unwrap(),
                        &projection.program,
                        Some(artifact.artifact()),
                        None,
                    );
                }
                programs.insert(name.clone(), projection.program);
                artifact
            } else {
                let artifact = compile_backend_program(&compiler, backend, &name, &program);
                if cache_dir.is_some() {
                    cache_store(
                        &cache_key(&name),
                        ".json.gz",
                        toolchain.as_ref().unwrap(),
                        &program,
                        Some(artifact.artifact()),
                        None,
                    );
                }
                programs.insert(name.clone(), program);
                artifact
            };
            backend_artifacts.insert(name, artifact);
        }
    }
    let artifact_summaries = backend_artifacts
        .iter()
        .map(|(name, artifact)| {
            (
                name.clone(),
                artifact.artifact().backend.name.clone(),
                artifact.artifact().artifact_kind.clone(),
                // The collection contains only artifacts that passed the
                // cache-ingress or compiler-emission verification above.
                true,
            )
        })
        .collect::<Vec<_>>();
    let session_admission_started = Instant::now();
    let backend_sessions: BTreeMap<_, _> = backend_artifacts
        .into_iter()
        .map(|(name, artifact)| {
            let artifact = artifact.into_artifact();
            let backend = artifact.backend.name.clone();
            let artifact_kind = artifact.artifact_kind.clone();
            let artifact_payload_bytes = artifact.bytes_hex.len() / 2;
            trace_event(json!({
                "event": "phase_begin",
                "phase": "retained_session_admission",
                "module": name,
                "backend": backend,
                "artifact_payload_bytes": artifact_payload_bytes
            }));
            let started = Instant::now();
            let session = OwnedExecutionSession::new_admitted(artifact)
                .unwrap_or_else(|error| {
                    reject_admission(json!({
                        "schema_version": "mncs.compiler.probe-admission/1",
                        "status": "error",
                        "backend": backend_name,
                        "module": name,
                        "reason": "session_error",
                        "detail": error,
                    }))
                });
            trace_phase(
                "retained_session_admission",
                started,
                json!({
                    "module": name,
                    "backend": backend,
                    "artifact_kind": artifact_kind,
                    "artifact_payload_bytes": artifact_payload_bytes,
                    "admitted": true
                }),
            );
            (name.clone(), session)
        })
        .collect();
    let retained_by_module: BTreeMap<String, bool> = backend_sessions
        .iter()
        .map(|(name, session)| (name.clone(), session.reused()))
        .collect();
    if matches!(
        backend_name.as_deref(),
        Some("cranelift" | mncs_codegen::CRANELIFT_BACKEND_NAME)
    ) {
        if let Err(error) =
            check_cranelift_retention(execution_modules.as_deref(), &retained_by_module)
        {
            reject_admission(error);
        }
    }
    let execution_status = json!({
        "backend": backend_name,
        "modules": backend_sessions.len(),
        "retained_sessions": retained_by_module.values().filter(|&&ready| ready).count(),
        "retained_by_module": retained_by_module,
        "compact_encoding_supported": true,
    });
    trace_phase(
        "retained_session_admission_total",
        session_admission_started,
        json!({
            "session_count": backend_sessions.len(),
            "retained_sessions": backend_sessions.values().filter(|session| session.reused()).count()
        }),
    );
    // One-shot public emission (P-VM-COMPILER-003 substance for the
    // direct path): same module/seed/cache environment as the
    // transport, but prints one sealed artifact and exits so
    // out-of-process runtimes, stores, and evidence pipelines can
    // consume frozen bytes without linking the compiler or speaking
    // the JSONL protocol.
    if let Some(module) =
        std::env::args().find_map(|arg| arg.strip_prefix("--emit-vm-artifact=").map(str::to_owned))
    {
        let program = programs
            .get(&module)
            .unwrap_or_else(|| panic!("--emit-vm-artifact for unknown module {module}"));
        let compiler = ReferenceCompiler::default();
        let artifact = emit_vm_artifact_for_probe(&compiler, program, backend_roots.as_ref())
            .expect("direct VM emission");
        println!("{}", json!({"module": module, "artifact": artifact}));
        return;
    }
    let stage0 = toolchain.as_ref().map(|identity| {
        format!(
            "{}/{}",
            short_hash(&identity.provisioned_revision),
            short_hash(&identity.lock_revision)
        )
    });
    if let Some(backend) = backend_name.as_deref() {
        let reused = backend_sessions
            .values()
            .filter(|session| session.reused())
            .count();
        eprintln!("mncs-stage0-probe backend={backend} modules={} retained_sessions={reused} artifacts={artifact_summaries:?} cache_hits={cache_hits} backend_artifact_cache_hits={backend_artifact_cache_hits} frontend_program_cache_hits={frontend_program_cache_hits} cache_misses={cache_misses} stage0={} ready_s={:.1}", backend_sessions.len(), stage0.as_deref().unwrap_or("cache=off"), t_start.elapsed().as_secs_f64());
    } else if cache_dir.is_some() {
        eprintln!("mncs-stage0-probe backend=none modules={} cache_hits={cache_hits} frontend_program_cache_hits={frontend_program_cache_hits} cache_misses={cache_misses} stage0={}", programs.len(), stage0.as_deref().unwrap_or("cache=off"));
    }
    let release_programs_after_identities = backend_name.is_some()
        && std::env::var("MNCS_PROBE_RELEASE_PROGRAMS_AFTER_IDENTITIES").as_deref() == Ok("1");
    if release_programs_after_identities {
        let mut record_types_cache = BTreeMap::<String, Value>::new();
        for line in io::stdin().lock().lines() {
            let DecodedProbeRequest {
                input,
                request_bytes: _,
                compact_response,
                request_kind,
                request_module,
                request_function,
                request_step_budget,
            } = decode_probe_request(line.unwrap());
            let dispatch_started = Instant::now();
            trace_event(json!({
                "event": "phase_begin",
                "phase": "request_execution",
                "request_kind": request_kind,
                "target_module": request_module,
                "target_function": request_function,
                "step_budget": request_step_budget
            }));
            let output = if input.get("execution_status").is_some() {
                ProbeReply::Json(execution_status.clone())
            } else if let Some(module) = input.get("record_types").and_then(Value::as_str) {
                if let Some(record_types) = record_types_cache.get(module) {
                    ProbeReply::Json(record_types.clone())
                } else {
                    let (record_types, function_count) = {
                        let program = programs
                            .get(module)
                            .unwrap_or_else(|| panic!("record_types for unknown module {module}"));
                        (
                            serde_json::to_value(&program.record_types).unwrap(),
                            program.functions.len(),
                        )
                    };
                    if backend_sessions.contains_key(module) {
                        record_types_cache.insert(module.to_owned(), record_types.clone());
                        programs.remove(module);
                        trace_event(json!({
                            "event": "program_release",
                            "module": module,
                            "reason": "backend session is admitted and record identities are retained",
                            "function_count": function_count
                        }));
                    }
                    ProbeReply::Json(record_types)
                }
            } else {
                let request = decode_execution_request(input);
                let session = backend_sessions
                    .get(&request.target.module)
                    .unwrap_or_else(|| {
                        panic!(
                            "program-release profile requires an admitted backend for {}",
                            request.target.module
                        )
                    });
                ProbeReply::Backend(session.execute(&request))
            };
            let (steps, status, valid) = output.observations();
            trace_phase(
                "request_execution",
                dispatch_started,
                json!({
                    "request_kind": request_kind,
                    "target_module": request_module,
                    "target_function": request_function,
                    "step_budget": request_step_budget,
                    "reported_steps": steps,
                    "reported_status": status,
                    "reported_valid": valid,
                    "reported_steps_semantics": match backend_name.as_deref() {
                        Some("research-bytecode") => "research-bytecode execution budget units",
                        Some("canonical-vm") => "canonical VM reported steps",
                        Some("cranelift") => "Cranelift does not report VM instruction steps",
                        _ => "not an instruction-count metric"
                    }
                }),
            );
            if telemetry_enabled() {
                trace_event(json!({
                    "event": "process_cost_report",
                    "report": mncs_model::cost_report()
                }));
            }
            write_probe_reply(output, compact_response, request_kind);
        }
        return;
    }
    let mut sessions: BTreeMap<String, BodyExecutionSession<'_>> = BTreeMap::new();
    for line in io::stdin().lock().lines() {
        // Local test transport over a pipe: requests carry whole native
        // Functions (deeply nested wire values), so the untrusted-input
        // recursion cap does not apply. Depth stays proportional to the
        // bounded fixture sources on this loop; never expose it to a
        // socket, and reach for serde_stacker before sending large
        // real-module Functions through verify-style requests.
        let DecodedProbeRequest {
            input,
            request_bytes,
            compact_response,
            request_kind,
            request_module,
            request_function,
            request_step_budget,
        } = decode_probe_request(line.unwrap());
        let dispatch_started = Instant::now();
        trace_event(json!({
            "event": "phase_begin",
            "phase": "request_execution",
            "request_kind": request_kind,
            "target_module": request_module,
            "target_function": request_function,
            "step_budget": request_step_budget
        }));
        let output = if let Some(text) = input.get("oracle").and_then(Value::as_str) {
            ProbeReply::Json(
                serde_json::to_value(mncs_syntax::parse(&envelope(text.to_owned()))).unwrap(),
            )
        } else if input.get("execution_status").is_some() {
            ProbeReply::Json(execution_status.clone())
        } else if let Some(module) = input.get("record_types").and_then(Value::as_str) {
            ProbeReply::Json(json!(programs[module].record_types))
        } else if let Some(request) = input.get("project_oracle") {
            let root = request["root"].as_str().expect("project root source");
            let generic_seeds = request
                .get("generic_seeds")
                .cloned()
                .map(serde_json::from_value::<Vec<HostGenericSeedRequest>>)
                .transpose()
                .expect("project oracle generic seeds")
                .unwrap_or_default();
            let mut imported = BTreeMap::new();
            for (module, text) in request["modules"].as_object().expect("project modules") {
                imported.insert(
                    module.clone(),
                    envelope(text.as_str().expect("module source").to_owned()),
                );
            }
            let resolver = Sources(imported);
            let result = ReferenceCompiler::default().front_end_with_resolver_and_seeds(
                envelope(root.to_owned()),
                &resolver,
                &generic_seeds,
            );
            let ssa = result
                .program
                .as_ref()
                .and_then(|program| program.lower_to_ssa().ok());
            let executions = request
                .get("calls")
                .and_then(Value::as_array)
                .into_iter()
                .flatten()
                .map(|call| {
                    let call: ExecutionRequest = serde_json::from_value(call.clone()).unwrap();
                    match (result.program.as_ref(), ssa.as_ref()) {
                        (Some(program), Some(ssa)) => {
                            json!(mncs_model::execute_ssa_module(program, ssa, &call))
                        }
                        _ => json!({"status": "invalid", "reason": "project oracle did not produce executable SSA"}),
                    }
                })
                .collect::<Vec<_>>();
            let program = result.program.as_ref().map(|program| {
                json!({
                    "module": program.module,
                    "dependencies": program.dependencies,
                    "functions": program.functions.iter().map(|function| json!({
                        "name": function.name,
                        "home_module": function.home_module,
                        "identity": mncs_model::function_id(
                            function.identity_namespace(&program.module),
                            &function.name,
                        ),
                        "generic_params": function.generic_params,
                        "inputs": function.inputs,
                        "outputs": function.outputs,
                        "effects": function.effects,
                        "capabilities": function.capabilities,
                    })).collect::<Vec<_>>(),
                    "record_types": program.record_types,
                    "finite_types": program.finite_types,
                })
            });
            ProbeReply::Json(json!({
                "valid": result.is_valid(),
                "diagnostics": result.diagnostics,
                "module_resolutions": result.module_resolutions,
                "program": program,
                "ssa": ssa,
                "executions": executions,
            }))
        } else if let Some(request) = input.get("compile_application") {
            ProbeReply::Json(application::compile_application(request, toolchain.as_ref()))
        } else if let Some(request) = input.get("emit_vm_artifact") {
            // Direct canonical emission: one sealed mncs.vm.artifact/1
            // for an elaborated module, no research payload involved.
            let module = request
                .get("module")
                .and_then(Value::as_str)
                .expect("emit_vm_artifact module");
            let program = programs
                .get(module)
                .unwrap_or_else(|| panic!("emit_vm_artifact for unknown module {module}"));
            let compiler = ReferenceCompiler::default();
            let artifact = emit_vm_artifact_for_probe(&compiler, program, backend_roots.as_ref())
                .expect("direct VM emission");
            ProbeReply::Json(json!({"module": module, "artifact": artifact}))
        } else if let Some(text) = input.get("elaborate").and_then(Value::as_str) {
            let result = ReferenceCompiler::default()
                .front_end_with_resolver(envelope(text.to_owned()), &NullResolver);
            ProbeReply::Json(serde_json::to_value(&result.diagnostics).unwrap())
        } else if let Some(text) = input.get("ssa").and_then(Value::as_str) {
            // Test-only Rust oracle: flow parity currently compares block
            // shape with Stage-0 SSA because MNCS has not built value SSA.
            // Remove this transport path when the canonical compiler test
            // runner can execute the same Rust SSA comparison directly.
            let result = ReferenceCompiler::default()
                .front_end_with_resolver(envelope(text.to_owned()), &NullResolver);
            let ssa = result
                .program
                .as_ref()
                .and_then(|program| program.lower_to_ssa().ok());
            ProbeReply::Json(json!({"diagnostics": result.diagnostics, "ssa": ssa}))
        } else {
            let request_decode_started = Instant::now();
            trace_event(json!({
                "event": "phase_begin",
                "phase": "execution_request_decode",
                "request_bytes": request_bytes,
                "target_module": request_module,
                "target_function": request_function
            }));
            let request = decode_execution_request(input);
            trace_phase(
                "execution_request_decode",
                request_decode_started,
                json!({
                    "target_module": request.target.module,
                    "target_function": request.target.function,
                    "argument_count": request.arguments.len(),
                    "type_argument_count": request.type_arguments.len()
                }),
            );
            if let Some(session) = backend_sessions.get(&request.target.module) {
                let execution_started = Instant::now();
                trace_mncs_function_execution_begin(
                    "backend_session",
                    backend_name.as_deref(),
                    &request,
                    true,
                );
                let result = session.execute(&request);
                trace_mncs_function_execution(
                    execution_started,
                    "backend_session",
                    backend_name.as_deref(),
                    &request,
                    result.status,
                    result.steps,
                    true,
                );
                ProbeReply::Backend(result)
            } else if let Some(session) = sessions.get(&request.target.module) {
                let execution_started = Instant::now();
                trace_mncs_function_execution_begin("reference_body_session", None, &request, true);
                let result = session.execute(&request);
                trace_mncs_function_execution(
                    execution_started,
                    "reference_body_session",
                    None,
                    &request,
                    result.status,
                    result.steps,
                    true,
                );
                ProbeReply::Reference(result)
            } else {
                let module = request.target.module.clone();
                let program = programs
                    .get(&module)
                    .unwrap_or_else(|| panic!("no retained backend or program for {module}"));
                let session_preparation_started = Instant::now();
                trace_event(json!({
                    "event": "phase_begin",
                    "phase": "reference_execution_session_preparation",
                    "target_module": module.as_str(),
                    "target_function": request.target.function.as_str()
                }));
                let session = BodyExecutionSession::new(program);
                trace_phase(
                    "reference_execution_session_preparation",
                    session_preparation_started,
                    json!({
                        "target_module": module.as_str(),
                        "target_function": request.target.function.as_str(),
                        "program_function_count": program.functions.len()
                    }),
                );
                sessions.insert(module.clone(), session);
                let execution_started = Instant::now();
                trace_mncs_function_execution_begin(
                    "reference_body_session",
                    None,
                    &request,
                    false,
                );
                let result = sessions[&module].execute(&request);
                trace_mncs_function_execution(
                    execution_started,
                    "reference_body_session",
                    None,
                    &request,
                    result.status,
                    result.steps,
                    false,
                );
                ProbeReply::Reference(result)
            }
        };
        let (steps, status, valid) = output.observations();
        trace_phase(
            "request_execution",
            dispatch_started,
            json!({
                "request_kind": request_kind,
                "target_module": request_module,
                "target_function": request_function,
                "step_budget": request_step_budget,
                "reported_steps": steps,
                "reported_steps_semantics": match backend_name.as_deref() {
                    Some("research-bytecode") => "research-bytecode execution budget units",
                    Some("canonical-vm") => "canonical VM reported steps",
                    Some("cranelift") => "not an instruction-count metric",
                    _ => "executor-specific; UNKNOWN",
                },
                "reported_status": status,
                "reported_valid": valid
            }),
        );
        if telemetry_enabled() {
            trace_event(json!({
                "event": "process_cost_report",
                "report": mncs_model::cost_report()
            }));
        }
        write_probe_reply(output, compact_response, request_kind);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use mncs_model::{
        BackendArtifact, BackendIdentity, CompilerArtifactRef, ExecutionTypeArgument,
        TransformationStatus,
    };

    #[test]
    fn counting_writer_counts_streamed_serialized_bytes() {
        let value = json!({"function": "compile_project_target", "pages": 894});
        let expected = serde_json::to_vec(&value).unwrap();
        let buffered = BufWriter::with_capacity(64 * 1024, Vec::new());
        let mut writer = CountingWriter::new(buffered);
        serde_json::to_writer(&mut writer, &value).unwrap();
        writer.flush().unwrap();

        assert_eq!(writer.bytes_written(), expected.len() as u64);
        assert_eq!(writer.inner.into_inner().unwrap(), expected);
    }

    #[test]
    fn backend_probe_retains_only_the_consumed_artifact_emission() {
        assert_eq!(
            backend_probe_emissions(),
            BTreeSet::from([ArtifactRepresentation::BackendArtifact])
        );
    }

    /// Hand-built identity with real in-memory driver parts and fixed
    /// file/toolchain parts, so each mutation test changes exactly one
    /// component.
    fn test_toolchain(backend_name: Option<&str>) -> ToolchainIdentity {
        let compiler = ReferenceCompiler::default();
        let (compiler_host, build_host) = native_host_identities();
        ToolchainIdentity {
            schema: TOOLCHAIN_IDENTITY_SCHEMA.to_owned(),
            lock_revision: "lock-rev-a".to_owned(),
            lock_source_profile: "0.18".to_owned(),
            provisioned_revision: "prov-rev-a".to_owned(),
            bootstrap_tree_sha256: "tree-a".to_owned(),
            bootstrap_cargo_lock_sha256: "cargolock-a".to_owned(),
            compiler_implementation: compiler.identity.clone(),
            pipeline_identity: compiler.pipeline.identity.clone(),
            language_profile: REFERENCE_LANGUAGE_PROFILE.to_owned(),
            backend_name: backend_name.map(str::to_owned),
            backend_configuration: backend_name.and_then(configuration_for_backend),
            target: backend_name.and_then(target_for_backend),
            compiler_host,
            build_host,
            rustc_version: "rustc-test".to_owned(),
        }
    }

    fn test_closure() -> Vec<(String, String)> {
        vec![("mncs.compiler.decl.v1".to_owned(), "decl-bytes".to_owned())]
    }

    fn test_seed(module: &str, function: &str, value: u32) -> HostGenericSeedRequest {
        HostGenericSeedRequest::from_request(
            module,
            function,
            &[ExecutionTypeArgument::Nat { value }],
        )
    }

    fn tiny_program() -> mncs_model::Program {
        let text = "mncs 0.10;\nmodule probe.tiny;\nrecord Token { kind: u64, start: u64, end: u64 }\nfn first(tokens: [Token; 2]) -> (result: Token) { return tokens[0]; }\n";
        let result = ReferenceCompiler::default()
            .front_end_with_resolver(envelope(text.to_owned()), &NullResolver);
        assert!(
            result.is_valid(),
            "tiny program valid: {:?}",
            result.diagnostics
        );
        result.program.unwrap()
    }

    fn callable_closure_program() -> mncs_model::Program {
        let text = "mncs 0.10; module probe.closure; fn leaf(x: u64) -> (result: u64) { return x; } fn helper(x: u64) -> (result: u64) { return leaf(x); } fn root(x: u64) -> (result: u64) { return helper(x); } fn unrelated(x: u64) -> (result: u64) { return x + 1; }";
        let result = ReferenceCompiler::default()
            .front_end_with_resolver(envelope(text.to_owned()), &NullResolver);
        assert!(
            result.is_valid(),
            "callable closure Program valid: {:?}",
            result.diagnostics
        );
        result.program.unwrap()
    }

    #[test]
    fn backend_root_projection_keeps_transitive_calls_and_excludes_unrelated_functions() {
        let program = callable_closure_program();
        let selection = parse_backend_root_selection(Some("root".to_owned()))
            .unwrap()
            .unwrap();
        let projection = backend_program_projection(program, &selection).unwrap();

        let names: BTreeSet<_> = projection
            .program
            .functions
            .iter()
            .map(|function| function.name.as_str())
            .collect();
        assert_eq!(names, BTreeSet::from(["helper", "leaf", "root"]));
        assert_eq!(projection.original_function_count, 4);
        assert_eq!(projection.included_function_identities.len(), 3);
        assert!(projection.program.validate().valid);
    }

    #[test]
    fn direct_vm_artifact_emits_only_selected_backend_roots() {
        let program = callable_closure_program();
        let roots = BTreeSet::from([("probe.closure".to_owned(), "root".to_owned())]);
        let artifact =
            vm_emit::emit_vm_artifact_with_roots(&ReferenceCompiler::default(), &program, &roots)
                .expect("selected-root VM artifact");
        let callables: BTreeSet<_> = artifact["callables"]
            .as_array()
            .expect("artifact callable list")
            .iter()
            .map(|callable| callable["name"].as_str().expect("callable name"))
            .collect();

        assert_eq!(callables, BTreeSet::from(["root"]));
        assert!(artifact["unsupported"].as_array().unwrap().is_empty());
    }

    #[test]
    fn backend_root_projection_requires_an_unambiguous_existing_root() {
        let program = callable_closure_program();
        let missing = parse_backend_root_selection(Some("missing".to_owned()))
            .unwrap()
            .unwrap();
        assert!(backend_program_projection(program, &missing)
            .unwrap_err()
            .contains("does not identify a function"));
    }

    #[test]
    fn generic_backend_root_uses_concrete_specialization_body_and_retains_provenance() {
        let text = "mncs 0.10; module probe.generic; fn identity<N: Nat>(x: u64) -> (result: u64) { return x; } fn unrelated(x: u64) -> (result: u64) { return x + 1; }";
        let result = ReferenceCompiler::default().front_end_with_seeds(
            envelope(text.to_owned()),
            &[test_seed("probe.generic", "identity", 4)],
        );
        assert!(
            result.is_valid(),
            "generic root Program valid: {:?}",
            result.diagnostics
        );
        let program = result.program.unwrap();
        let selection = parse_backend_root_selection(Some("identity".to_owned()))
            .unwrap()
            .unwrap();
        let root_exports = executable_backend_root_exports(&program, &selection).unwrap();
        let projection = backend_program_projection(program, &selection).unwrap();

        assert_eq!(projection.body_function_count, 1);
        assert_eq!(projection.retained_specialization_count, 1);
        assert_eq!(root_exports.len(), 1);
        assert!(projection
            .program
            .functions
            .iter()
            .any(|function| function.name == "identity" && function.body.is_none()));
        assert!(projection
            .program
            .functions
            .iter()
            .any(|function| function.name != "identity" && function.body.is_some()));
        assert!(projection.program.validate().valid);
    }

    #[test]
    fn backend_root_cache_identity_is_order_independent_and_isolated() {
        let base = "base-backend-key";
        let first = parse_backend_root_selection(Some("root,helper".to_owned()))
            .unwrap()
            .unwrap();
        let same = parse_backend_root_selection(Some("helper,root,root".to_owned()))
            .unwrap()
            .unwrap();
        let different = parse_backend_root_selection(Some("root".to_owned()))
            .unwrap()
            .unwrap();
        assert_eq!(
            backend_root_cache_key(base, &first),
            backend_root_cache_key(base, &same)
        );
        assert_ne!(
            backend_root_cache_key(base, &first),
            backend_root_cache_key(base, &different)
        );
    }

    fn test_artifact() -> BackendArtifact {
        BackendArtifact::new(
            BackendIdentity::new("test-backend", "0.1"),
            CompilerArtifactRef::new(ArtifactRepresentation::Semantic, "test-schema", "test-fp"),
            TargetContractRef::new("test-target", BTreeMap::new(), Vec::new(), Vec::new()),
            "test-format",
            b"bytes",
            vec!["f".to_owned()],
            Vec::new(),
            Vec::new(),
            Vec::new(),
            Vec::new(),
            Vec::new(),
            Vec::new(),
            TransformationStatus::Pass,
        )
    }

    #[test]
    fn same_full_identity_hits() {
        let toolchain = test_toolchain(Some("cranelift"));
        let closure = test_closure();
        assert_eq!(
            cache_key_hex(&toolchain, "mncs.compiler.decl.v1", &closure, "seeds"),
            cache_key_hex(&toolchain, "mncs.compiler.decl.v1", &closure, "seeds"),
        );
    }

    #[test]
    fn source_change_misses() {
        let toolchain = test_toolchain(Some("cranelift"));
        let before = test_closure();
        let after = vec![(
            "mncs.compiler.decl.v1".to_owned(),
            "decl-bytes-changed".to_owned(),
        )];
        assert_ne!(
            cache_key_hex(&toolchain, "mncs.compiler.decl.v1", &before, "seeds"),
            cache_key_hex(&toolchain, "mncs.compiler.decl.v1", &after, "seeds"),
        );
    }

    #[test]
    fn seed_change_misses() {
        let toolchain = test_toolchain(Some("cranelift"));
        let closure = test_closure();
        assert_ne!(
            cache_key_hex(&toolchain, "mncs.compiler.decl.v1", &closure, "seeds-a"),
            cache_key_hex(&toolchain, "mncs.compiler.decl.v1", &closure, "seeds-b"),
        );
    }

    #[test]
    fn frontend_cache_is_backend_independent_and_module_seed_scoped() {
        let cranelift = test_toolchain(Some("cranelift"));
        let research = test_toolchain(Some("research-bytecode"));
        let closure = test_closure();
        let module_seed = test_seed("mncs.compiler.project.v1", "compile_project_target", 1024);
        let unrelated_seed = test_seed("mncs.compiler.lexer.v1", "lex", 64);
        let changed_module_seed =
            test_seed("mncs.compiler.project.v1", "compile_project_target", 512);
        let only_module = module_seeds_for("mncs.compiler.project.v1", &[module_seed.clone()]);
        let with_unrelated = module_seeds_for(
            "mncs.compiler.project.v1",
            &[module_seed.clone(), unrelated_seed],
        );
        let changed = module_seeds_for("mncs.compiler.project.v1", &[changed_module_seed]);

        assert_eq!(only_module, with_unrelated);
        assert_ne!(only_module, changed);
        assert_ne!(
            cache_key_hex(
                &cranelift,
                "mncs.compiler.project.v1",
                &closure,
                "same-seeds"
            ),
            cache_key_hex(
                &research,
                "mncs.compiler.project.v1",
                &closure,
                "same-seeds"
            ),
            "backend artifact identities must remain distinct",
        );
        assert_eq!(
            frontend_cache_key_hex(
                &cranelift,
                "mncs.compiler.project.v1",
                "decl-bytes",
                &only_module,
            ),
            frontend_cache_key_hex(
                &research,
                "mncs.compiler.project.v1",
                "decl-bytes",
                &with_unrelated,
            ),
            "backend and unrelated module seeds must not invalidate a frontend Program",
        );
        assert_ne!(
            frontend_cache_key_hex(
                &cranelift,
                "mncs.compiler.project.v1",
                "decl-bytes",
                &only_module,
            ),
            frontend_cache_key_hex(
                &cranelift,
                "mncs.compiler.project.v1",
                "decl-bytes",
                &changed,
            ),
            "the target module's own specialization must invalidate its Program",
        );
        assert_ne!(
            frontend_cache_key_hex(
                &cranelift,
                "mncs.compiler.project.v1",
                "decl-bytes",
                &only_module,
            ),
            frontend_cache_key_hex(
                &cranelift,
                "mncs.compiler.project.v1",
                "decl-bytes changed",
                &only_module,
            ),
            "a module source edit must invalidate its own Program",
        );
    }

    #[test]
    fn frontend_program_reuse_tracks_only_resolved_module_sources() {
        let dep = "mncs 0.18; module cache.dep; fn answer(x: u64) -> (r: u64) { return x; }";
        let root = "mncs 0.18; module cache.root; use cache.dep as dep; fn run() -> (r: u64) { return dep.answer(42); }";
        let unused = "mncs 0.18; module cache.unused; fn untouched() -> (r: u64) { return 1; }";
        let closure = vec![
            ("cache.dep".to_owned(), dep.to_owned()),
            ("cache.root".to_owned(), root.to_owned()),
            ("cache.unused".to_owned(), unused.to_owned()),
        ];
        let resolver = Sources(
            closure
                .iter()
                .map(|(name, source)| (name.clone(), envelope(source.clone())))
                .collect(),
        );
        let result = ReferenceCompiler::default().front_end_with_resolver_and_seeds(
            envelope(root.to_owned()),
            &resolver,
            &[],
        );
        assert!(
            result.is_valid(),
            "application frontend: {:?}",
            result.diagnostics
        );
        let program = result.program.as_ref().expect("valid frontend Program");
        let metadata = frontend_cache_metadata(
            "cache.root",
            root,
            program,
            &result.module_resolutions,
            &closure,
        )
        .unwrap_or_else(|| {
            panic!(
                "dependency metadata did not close Program dependencies {:?} over resolutions {:?}",
                program.dependencies, result.module_resolutions
            )
        });
        assert!(frontend_cache_matches(
            Some(&metadata),
            "cache.root",
            root,
            program,
            &closure,
        ));
        let invalid_root = format!("{root}\nfn broken( -> )");
        assert!(!frontend_cache_matches(
            Some(&metadata),
            "cache.root",
            &invalid_root,
            program,
            &closure,
        ));

        let mut irrelevant_edit = closure.clone();
        irrelevant_edit[2].1.push(' ');
        assert!(frontend_cache_matches(
            Some(&metadata),
            "cache.root",
            root,
            program,
            &irrelevant_edit,
        ));

        let mut dependency_edit = closure.clone();
        dependency_edit[0].1 = dep.replace("return x;", "return x + 1;");
        assert!(!frontend_cache_matches(
            Some(&metadata),
            "cache.root",
            root,
            program,
            &dependency_edit,
        ));
    }

    #[test]
    fn frontend_program_entry_loads_under_each_backend_identity() {
        let cranelift = frontend_toolchain_identity(&test_toolchain(Some("cranelift")));
        let research = frontend_toolchain_identity(&test_toolchain(Some("research-bytecode")));
        let program = tiny_program();
        let entry = serde_json::to_vec(&serde_json::json!({
            "identity": cranelift,
            "program": program,
            "artifact": serde_json::Value::Null,
        }))
        .unwrap();
        let (loaded, artifact, frontend) =
            parse_cache_entry(&entry, &research, None).expect("backend-independent Program hit");
        assert!(artifact.is_none());
        assert!(frontend.is_none());
        assert_eq!(loaded.module, program.module);
    }

    #[test]
    fn backend_change_misses() {
        let cranelift = test_toolchain(Some("cranelift"));
        let bytecode = test_toolchain(Some("research-bytecode"));
        assert!(cranelift.backend_configuration.is_some());
        assert!(bytecode.backend_configuration.is_some());
        let closure = test_closure();
        assert_ne!(
            cache_key_hex(&cranelift, "m", &closure, ""),
            cache_key_hex(&bytecode, "m", &closure, ""),
        );
        let none = test_toolchain(None);
        assert_ne!(
            cache_key_hex(&cranelift, "m", &closure, ""),
            cache_key_hex(&none, "m", &closure, ""),
        );
    }

    #[test]
    fn stage0_and_toolchain_change_misses() {
        let base = test_toolchain(Some("cranelift"));
        let closure = test_closure();
        let base_key = cache_key_hex(&base, "m", &closure, "");
        let mutations: [fn(&mut ToolchainIdentity); 9] = [
            |t: &mut ToolchainIdentity| t.lock_revision = "lock-rev-b".to_owned(),
            |t: &mut ToolchainIdentity| t.lock_source_profile = "0.19".to_owned(),
            |t: &mut ToolchainIdentity| t.provisioned_revision = "prov-rev-b".to_owned(),
            |t: &mut ToolchainIdentity| t.bootstrap_tree_sha256 = "tree-b".to_owned(),
            |t: &mut ToolchainIdentity| t.bootstrap_cargo_lock_sha256 = "cargolock-b".to_owned(),
            |t: &mut ToolchainIdentity| t.compiler_implementation.version = "9.9.9".to_owned(),
            |t: &mut ToolchainIdentity| t.compiler_host.architecture = "other-arch".to_owned(),
            |t: &mut ToolchainIdentity| t.build_host.toolchain = "rust-9.9.9".to_owned(),
            |t: &mut ToolchainIdentity| t.rustc_version = "rustc-other".to_owned(),
        ];
        for mutate in mutations {
            let mut changed = base.clone();
            mutate(&mut changed);
            assert_ne!(
                base_key,
                cache_key_hex(&changed, "m", &closure, ""),
                "toolchain mutation must miss"
            );
        }
    }

    #[test]
    fn corrupt_or_stale_entry_is_safe_miss() {
        let toolchain = test_toolchain(None);
        // Not JSON at all.
        assert!(parse_cache_entry(b"not json", &toolchain, None).is_none());
        // Valid JSON but no entry shape.
        assert!(parse_cache_entry(b"{}", &toolchain, None).is_none());
        let program = tiny_program();
        // Well-formed entry under a different toolchain identity.
        let mut other = toolchain.clone();
        other.provisioned_revision = "prov-rev-b".to_owned();
        let stale = serde_json::to_vec(&serde_json::json!({
            "identity": other,
            "program": program,
            "artifact": serde_json::Value::Null,
        }))
        .unwrap();
        assert!(parse_cache_entry(&stale, &toolchain, None).is_none());
        // Legacy v1 entry without an identity echo.
        let legacy = serde_json::to_vec(&serde_json::json!({
            "program": program,
            "artifact": serde_json::Value::Null,
        }))
        .unwrap();
        assert!(parse_cache_entry(&legacy, &toolchain, None).is_none());
        // Matching identity but an artifact that fails validation.
        let backended = test_toolchain(Some("cranelift"));
        let mut tampered = test_artifact();
        tampered.identity = SemanticId("mncs:bogus:artifact".to_owned());
        assert!(!tampered.identity_is_valid());
        let bad_artifact = serde_json::to_vec(&serde_json::json!({
            "identity": backended,
            "program": program,
            "artifact": tampered,
        }))
        .unwrap();
        assert!(parse_cache_entry(&bad_artifact, &backended, Some("cranelift")).is_none());
        // Matching identity but an unparseable artifact.
        let unparseable = serde_json::to_vec(&serde_json::json!({
            "identity": backended,
            "program": program,
            "artifact": {"broken": true},
        }))
        .unwrap();
        assert!(parse_cache_entry(&unparseable, &backended, Some("cranelift")).is_none());
        // A completed frontend Program remains reusable when its backend
        // compile did not produce an artifact.
        let interrupted_backend = serde_json::to_vec(&serde_json::json!({
            "identity": backended,
            "program": program,
            "artifact": serde_json::Value::Null,
        }))
        .unwrap();
        let (loaded, artifact, frontend) =
            parse_cache_entry(&interrupted_backend, &backended, Some("cranelift"))
                .expect("frontend-only backend cache hit");
        assert!(artifact.is_none());
        assert!(frontend.is_none());
        assert_eq!(loaded.module, program.module);
    }

    #[test]
    fn round_trip_entry_hits() {
        let program = tiny_program();
        let plain = test_toolchain(None);
        let entry = serde_json::to_vec(&serde_json::json!({
            "identity": plain,
            "program": program,
            "artifact": serde_json::Value::Null,
        }))
        .unwrap();
        let (loaded, artifact, frontend) = parse_cache_entry(&entry, &plain, None).expect("hit");
        assert!(artifact.is_none());
        assert!(frontend.is_none());
        assert_eq!(loaded.module, program.module);
        let backended = test_toolchain(Some("cranelift"));
        let frontend_only = serde_json::to_vec(&serde_json::json!({
            "identity": backended,
            "program": program,
            "artifact": serde_json::Value::Null,
        }))
        .unwrap();
        assert!(
            parse_cache_entry(&frontend_only, &backended, Some("cranelift"))
                .is_some_and(|(_, artifact, _frontend)| artifact.is_none())
        );
        let backended = test_toolchain(Some("cranelift"));
        let artifact = test_artifact();
        assert!(artifact.identity_is_valid());
        let entry = serde_json::to_vec(&serde_json::json!({
            "identity": backended,
            "program": program,
            "artifact": artifact,
        }))
        .unwrap();
        assert!(parse_cache_entry(&entry, &backended, Some("cranelift"))
            .is_some_and(|(_, artifact, _frontend)| artifact.is_some()));
    }

    #[test]
    fn gather_reads_pins_and_tree() {
        let root =
            std::env::temp_dir().join(format!("probe-cache-test-{}-gather", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        let bootstrap = root.join("bootstrap");
        std::fs::create_dir_all(bootstrap.join("crates")).unwrap();
        std::fs::write(
            root.join("lock.json"),
            r#"{"revision": "rev-1", "source_profile": "0.18"}"#,
        )
        .unwrap();
        std::fs::write(bootstrap.join("revision"), "rev-1\n").unwrap();
        std::fs::write(bootstrap.join("Cargo.lock"), "lock-bytes").unwrap();
        std::fs::write(bootstrap.join("crates").join("a.rs"), "fn a() {}").unwrap();
        // Build outputs must not affect the tree digest.
        std::fs::create_dir_all(bootstrap.join("target").join("release")).unwrap();
        std::fs::write(
            bootstrap.join("target").join("release").join("big"),
            vec![7u8; 1024],
        )
        .unwrap();
        std::fs::create_dir_all(bootstrap.join("target-verification").join("release")).unwrap();
        std::fs::write(
            bootstrap
                .join("target-verification")
                .join("release")
                .join("big"),
            vec![7u8; 1024],
        )
        .unwrap();
        let first = gather_toolchain_identity(None, &root.join("lock.json"), &bootstrap);
        assert_eq!(first.lock_revision, "rev-1");
        assert_eq!(first.lock_source_profile, "0.18");
        assert_eq!(first.provisioned_revision, "rev-1");
        assert_ne!(first.bootstrap_tree_sha256, UNKNOWN_IDENTITY_PART);
        // A target/ rebuild does not change the tree digest.
        std::fs::write(
            bootstrap.join("target").join("release").join("big"),
            vec![8u8; 2048],
        )
        .unwrap();
        std::fs::write(
            bootstrap
                .join("target-verification")
                .join("release")
                .join("big"),
            vec![8u8; 2048],
        )
        .unwrap();
        let second = gather_toolchain_identity(None, &root.join("lock.json"), &bootstrap);
        assert_eq!(
            first.bootstrap_tree_sha256, second.bootstrap_tree_sha256,
            "Cargo build outputs must not affect the bootstrap source identity"
        );
        // A source change does.
        std::fs::write(bootstrap.join("crates").join("a.rs"), "fn a() { 1 }").unwrap();
        let third = gather_toolchain_identity(None, &root.join("lock.json"), &bootstrap);
        assert_ne!(first.bootstrap_tree_sha256, third.bootstrap_tree_sha256);
        // Missing files degrade to explicit unknowns, never a panic.
        let missing =
            gather_toolchain_identity(None, &root.join("no-lock.json"), &root.join("no-bootstrap"));
        assert_eq!(missing.lock_revision, UNKNOWN_IDENTITY_PART);
        assert_eq!(missing.provisioned_revision, UNKNOWN_IDENTITY_PART);
        assert_eq!(missing.bootstrap_tree_sha256, UNKNOWN_IDENTITY_PART);
        assert_eq!(missing.bootstrap_cargo_lock_sha256, UNKNOWN_IDENTITY_PART);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn compact_probe_reply_matches_tagged_decoded_structure() {
        use mncs_model::{
            ExecutionResult, ExecutionStatus, ExecutionTarget, ExecutionValue, IntegerType,
        };
        use std::sync::Arc;

        let u64_ty = IntegerType {
            bits: 64,
            signed: false,
        };
        let complex = ExecutionValue::Record {
            type_identity: SemanticId("mncs:0.2:record:test::Outer".to_owned()),
            name: "Outer".to_owned(),
            fields: Arc::new(vec![
                (
                    "flag".to_owned(),
                    ExecutionValue::Boolean { value: true },
                ),
                (
                    "count".to_owned(),
                    ExecutionValue::Integer {
                        value: 42,
                        ty: u64_ty,
                    },
                ),
                (
                    "bytes".to_owned(),
                    ExecutionValue::Sequence {
                        values: Arc::new(vec![
                            ExecutionValue::Byte { value: 65 },
                            ExecutionValue::Byte { value: 66 },
                        ]),
                    },
                ),
                (
                    "tag".to_owned(),
                    ExecutionValue::Finite {
                        type_identity: SemanticId("mncs:0.2:finite:test::Tag".to_owned()),
                        variant_identity: SemanticId("mncs:0.2:variant:test::Tag::Some".to_owned()),
                        discriminant: 1,
                        payload: Arc::new(vec![(
                            "val".to_owned(),
                            ExecutionValue::Integer {
                                value: -7,
                                ty: IntegerType {
                                    bits: 64,
                                    signed: true,
                                },
                            },
                        )]),
                    },
                ),
                (
                    "vec".to_owned(),
                    ExecutionValue::Vector {
                        values: Arc::new(vec![ExecutionValue::Integer {
                            value: 9,
                            ty: u64_ty,
                        }]),
                    },
                ),
            ]),
        };
        let reply = ProbeReply::Reference(ExecutionResult {
            schema_version: "0.1".to_owned(),
            status: ExecutionStatus::Returned,
            target: ExecutionTarget {
                module: "test.v1".to_owned(),
                function: "f".to_owned(),
            },
            program_identity: None,
            program_fingerprint: None,
            function_identity: None,
            returned: vec![complex],
            steps: 3,
            failure: None,
            trace: Vec::new(),
            trace_truncated: false,
            effects: Vec::new(),
        });
        let mut encoded_bytes = Vec::new();
        write_compact_probe_reply(&mut encoded_bytes, &reply).unwrap();
        let encoded = String::from_utf8(encoded_bytes).unwrap();
        assert!(
            encoded.ends_with("\"value_encoding\":\"compact\"}"),
            "expected compact suffix marker in {encoded}"
        );
        let parsed: Value = serde_json::from_str(&encoded).unwrap();
        assert_eq!(
            parsed["returned"][0],
            json!({
                "flag": true,
                "count": 42,
                "bytes": [65, 66],
                "tag": { "$v": 1, "$p": { "val": -7 } },
                "vec": { "vector": { "values": [9] } }
            })
        );
    }

    #[test]
    fn compact_execution_value_writes_deep_records_without_recursive_calls() {
        use mncs_model::ExecutionValue;
        use std::sync::Arc;

        const DEPTH: usize = 16_384;
        let mut value = ExecutionValue::Byte { value: 7 };
        for _ in 0..DEPTH {
            value = ExecutionValue::Record {
                type_identity: SemanticId("test:record:nested".to_owned()),
                name: "Nested".to_owned(),
                fields: Arc::new(vec![("child".to_owned(), value)]),
            };
        }

        let mut encoded = Vec::new();
        write_compact_values(&mut encoded, std::slice::from_ref(&value)).unwrap();

        // Tear down the nested Arc values iteratively too, so the regression
        // tests serialization depth without depending on recursive Drop.
        let mut current = value;
        loop {
            match current {
                ExecutionValue::Record { fields, .. } => {
                    let fields = Arc::try_unwrap(fields)
                        .expect("the test owns each nested record field vector");
                    let mut fields = fields.into_iter();
                    current = fields.next().expect("one nested child").1;
                    assert!(fields.next().is_none());
                }
                ExecutionValue::Byte { value: 7 } => break,
                other => panic!("unexpected value after nested record: {other:?}"),
            }
        }

        assert_eq!(encoded.len(), DEPTH * 10 + 3);
        assert!(encoded.starts_with(b"[{\"child\":{\"child\":"));
        assert_eq!(encoded.iter().filter(|byte| **byte == b'{').count(), DEPTH);
        assert_eq!(encoded.iter().filter(|byte| **byte == b'}').count(), DEPTH);
        assert_eq!(encoded[DEPTH * 9 + 1], b'7');
        assert!(encoded[DEPTH * 9 + 2..encoded.len() - 1]
            .iter()
            .all(|byte| *byte == b'}'));
        assert_eq!(encoded.last(), Some(&b']'));
    }

    #[test]
    fn decode_execution_request_expands_compact_sequence_hex() {
        let standard = json!({
            "schema_version": "0.1",
            "target": { "module": "test.v1", "function": "f" },
            "arguments": [
                {
                    "record": {
                        "type_identity": "mncs:0.2:record:test::Snap",
                        "name": "Snap",
                        "fields": [[
                            "fingerprint",
                            { "sequence": { "values": [
                                { "byte": { "value": 77 } },
                                { "byte": { "value": 78 } }
                            ] } }
                        ]]
                    }
                },
                {
                    "sequence": {
                        "values": [{
                            "sequence": { "values": [
                                { "byte": { "value": 0 } },
                                { "byte": { "value": 255 } }
                            ] }
                        }]
                    }
                },
                { "integer": { "value": 3, "type": { "bits": 64, "signed": false } } }
            ],
            "step_budget": 1000
        });
        let compact = json!({
            "schema_version": "0.1",
            "target": { "module": "test.v1", "function": "f" },
            "arguments": [
                {
                    "record": {
                        "type_identity": "mncs:0.2:record:test::Snap",
                        "name": "Snap",
                        "fields": [[ "fingerprint", { "sequence_hex": "4d4e" } ]]
                    }
                },
                {
                    "sequence": {
                        "values": [{ "sequence_hex": "00ff" }]
                    }
                },
                { "integer": { "value": 3, "type": { "bits": 64, "signed": false } } }
            ],
            "step_budget": 1000
        });
        let expected: ExecutionRequest = serde_json::from_value(standard).unwrap();
        let actual = decode_execution_request(compact);
        assert_eq!(actual, expected);
    }
}
