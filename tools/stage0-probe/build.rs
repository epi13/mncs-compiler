//! Local producer build receipt. This is bootstrap provenance, not attestation.
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    path::{Path, PathBuf},
};
fn hash(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
fn resolve_executable(configured: &str) -> PathBuf {
    let path = PathBuf::from(configured);
    if path.components().count() > 1 || path.is_absolute() {
        return path.canonicalize().expect("canonical build tool path");
    }
    std::env::split_paths(&std::env::var_os("PATH").expect("build PATH"))
        .map(|directory| directory.join(&path))
        .find_map(|candidate| candidate.canonicalize().ok())
        .expect("resolve build tool through PATH")
}
fn executable_identity(name: &str) -> serde_json::Value {
    let configured = std::env::var(name).expect("selected build tool path");
    let path = resolve_executable(&configured);
    println!("cargo:rerun-if-env-changed={name}");
    println!("cargo:rerun-if-changed={}", path.display());
    serde_json::json!({"configured_path":configured,"resolved_path":path.display().to_string(),"sha256":hash(&std::fs::read(path).expect("read build tool"))})
}
fn collect(root: &Path, path: &Path, rows: &mut BTreeMap<String, String>) {
    if path.is_dir() {
        if matches!(
            path.file_name().and_then(|n| n.to_str()),
            Some("target" | ".git")
        ) {
            return;
        }
        let mut files: Vec<_> = std::fs::read_dir(path)
            .unwrap()
            .map(|e| e.unwrap().path())
            .collect();
        files.sort();
        for file in files {
            collect(root, &file, rows);
        }
    } else if path.is_file() {
        let name = path
            .strip_prefix(root)
            .unwrap()
            .to_string_lossy()
            .replace('\\', "/");
        println!("cargo:rerun-if-changed={}", path.display());
        rows.insert(name, hash(&std::fs::read(path).unwrap()));
    }
}
fn main() {
    println!("cargo:rustc-check-cfg=cfg(mncs_vm_oracle)");
    let root = PathBuf::from(std::env::var("CARGO_MANIFEST_DIR").unwrap())
        .parent()
        .unwrap()
        .parent()
        .unwrap()
        .to_path_buf();
    let mut inputs = BTreeMap::new();
    // Exact compiled adapter and pinned dependency closure. No current self-hosting claim.
    let roots = [
        "tools/stage0-probe/src",
        "tools/stage0-probe/build.rs",
        "tools/stage0-probe/Cargo.toml",
        "tools/stage0-probe/Cargo.lock",
        "tools/vm_emit.rs",
        "bootstrap/artifact_admission.json",
        "src/compiler/artifact_admission.mncs",
        "tools/vm-artifact-codec/src",
        "tools/vm-artifact-codec/Cargo.toml",
        "mncs-language.lock.json",
        ".bootstrap/crates",
        ".bootstrap/Cargo.toml",
        ".bootstrap/Cargo.lock",
        ".bootstrap/revision",
        ".bootstrap/library/stdlib-bundle.json",
    ];
    for name in roots {
        let path = root.join(name);
        if path.is_dir() {
            println!("cargo:rerun-if-changed={}", path.display());
        }
        collect(&root, &path, &mut inputs);
    }
    let policy = "bootstrap/artifact_admission.json";
    assert_eq!(
        inputs[policy],
        "bcff59af4361a829cc94c5f92c7b3496c06835ab0713da361eb2aa30cdba6b4b"
    );
    let catalogue: serde_json::Value =
        serde_json::from_slice(&std::fs::read(root.join(policy)).unwrap()).unwrap();
    assert_eq!(
        catalogue["source_sha256"],
        inputs["src/compiler/artifact_admission.mncs"]
    );
    // Cargo must refresh the observation after a commit/worktree HEAD change.
    for arguments in [
        vec!["rev-parse", "--git-path", "HEAD"],
        vec!["symbolic-ref", "-q", "HEAD"],
    ] {
        if let Ok(output) = std::process::Command::new("git")
            .arg("-C")
            .arg(&root)
            .args(&arguments)
            .output()
        {
            if output.status.success() {
                let name = String::from_utf8_lossy(&output.stdout).trim().to_owned();
                let path = if arguments[0] == "symbolic-ref" {
                    std::process::Command::new("git")
                        .arg("-C")
                        .arg(&root)
                        .args(["rev-parse", "--git-path", &name])
                        .output()
                        .ok()
                        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_owned())
                        .unwrap_or(name)
                } else {
                    name
                };
                println!("cargo:rerun-if-changed={}", root.join(path).display());
            }
        }
    }
    println!("cargo:rerun-if-env-changed=RUSTFLAGS");
    let revision = std::process::Command::new("git")
        .args(["-C", root.to_str().unwrap(), "rev-parse", "HEAD"])
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_owned());
    let dirty_status = std::process::Command::new("git")
        .args([
            "-C",
            root.to_str().unwrap(),
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
        ])
        .env("GIT_OPTIONAL_LOCKS", "0")
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| {
            String::from_utf8_lossy(&o.stdout)
                .lines()
                .map(str::to_owned)
                .collect::<Vec<_>>()
        })
        .unwrap_or_default();
    let changed: std::collections::BTreeSet<String> = dirty_status
        .iter()
        .filter_map(|line| {
            (line.len() >= 4).then(|| {
                line[3..]
                    .rsplit(" -> ")
                    .next()
                    .unwrap_or(&line[3..])
                    .to_owned()
            })
        })
        .collect();
    let dirty_inputs: BTreeMap<String, String> = inputs
        .iter()
        .filter(|(path, _)| changed.contains(*path))
        .map(|(path, identity)| (path.clone(), identity.clone()))
        .collect();
    let stage0_revision = std::fs::read_to_string(root.join(".bootstrap/revision"))
        .unwrap()
        .trim()
        .to_owned();
    let rustc_identity = executable_identity("RUSTC");
    let cargo_identity = executable_identity("CARGO");
    let compiler = std::process::Command::new(rustc_identity["configured_path"].as_str().unwrap())
        .arg("-vV")
        .output()
        .unwrap();
    let cargo_version =
        std::process::Command::new(cargo_identity["configured_path"].as_str().unwrap())
            .arg("--version")
            .output()
            .ok()
            .map(|value| String::from_utf8_lossy(&value.stdout).trim().to_owned());
    let receipt = serde_json::json!({"schema_version":"mncs.compiler-producer-build/1", "repository":"mncs-compiler", "producer_kind":"stage0-bootstrap-direct-emitter", "source_revision":revision, "dirty_content_identity":hash(&serde_json::to_vec(&dirty_inputs).unwrap()), "dirty_input_count":dirty_inputs.len(), "source_inputs":inputs, "source_input_roots":roots, "stage0_revision":stage0_revision, "rustc":String::from_utf8_lossy(&compiler.stdout).trim(), "build_configuration":{"profile":std::env::var("PROFILE").ok(),"target":std::env::var("TARGET").ok(),"opt_level":std::env::var("OPT_LEVEL").ok(),"rustflags":std::env::var("RUSTFLAGS").ok(),"cargo_version":cargo_version,"toolchain_executables":{"cargo":cargo_identity,"rustc":rustc_identity}}, "assurance":"local build observation; not independent attestation"});
    let bytes = serde_json::to_vec(&receipt).unwrap();
    let value =
        serde_json::json!({"identity":format!("sha256:{}", hash(&bytes)), "receipt":receipt});
    std::fs::write(
        PathBuf::from(std::env::var("OUT_DIR").unwrap()).join("producer.json"),
        serde_json::to_vec(&value).unwrap(),
    )
    .unwrap();
}
