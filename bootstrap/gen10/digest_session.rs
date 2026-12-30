// Exercise grant changes without rebuilding the artifact or the session.
use mncs_codegen::{
    BackendExecutionSession, lower_with_backend, plan_for_backend, selected_ssa_ref,
};
use mncs_model::{
    BackendArtifact, ExecutionPolicy, ExecutionRequest, ExecutionStatus, ExecutionTarget,
    ExecutionValue, HostGrant,
};
use sha2::{Digest, Sha256};

fn artifact(backend: &str) -> BackendArtifact {
    let source = mncs_syntax::SourceEnvelope::inline(
        mncs_syntax::SourceArtifactKind::Program,
        "digest-session",
        include_str!("wasm_digest.mncs").to_owned(),
    );
    let parsed = mncs_syntax::parse(&source);
    assert!(parsed.is_valid(), "{:?}", parsed.diagnostics);
    let program = mncs_compiler::elaborate_program(&parsed.ast.unwrap()).unwrap();
    assert!(program.validate().valid);
    let ssa = program.lower_to_ssa().unwrap();
    let selected = selected_ssa_ref(&ssa);
    let plan = plan_for_backend(backend, selected.clone()).unwrap();
    lower_with_backend(backend, &program, &ssa, selected, &plan)
        .artifact
        .unwrap()
}

fn bytes(data: &[u8]) -> ExecutionValue {
    ExecutionValue::Sequence {
        values: data
            .iter()
            .map(|&b| ExecutionValue::Byte { value: b.into() })
            .collect::<Vec<_>>()
            .into(),
    }
}

fn paired_request(data: &[u8], mask: u8) -> (ExecutionRequest, Vec<HostGrant>) {
    let request = ExecutionRequest {
        schema_version: mncs_model::EXECUTION_REQUEST_SCHEMA_VERSION.into(),
        target: ExecutionTarget {
            module: "proof.wasm_digest".into(),
            function: "paired".into(),
        },
        arguments: vec![bytes(data)],
        type_arguments: vec![],
        step_budget: 8192,
        policy: ExecutionPolicy::default(),
        host_grants: vec![],
        call_depth_budget: None,
    };
    let grants: Vec<_> = ["audit", "review"]
        .into_iter()
        .enumerate()
        .filter(|(i, _)| mask & (1 << i) != 0)
        .map(|(_, name)| HostGrant {
            capability: name.into(),
            locator: "session-test".into(),
            bytes: vec![],
        })
        .collect();
    (request, grants)
}

fn exercise(session: &BackendExecutionSession<'_>, salt: u8, mask: u8) {
    use ExecutionStatus::*;
    let data = [salt, 0, 255];
    let (request, grants) = paired_request(&data, mask);
    let observed = session.execute(&request.with_host_grants_observed(&grants));
    let result = session.execute(&request.with_host_grants(&grants));
    assert_eq!(observed.status, result.status);
    assert_eq!(observed.effects, result.effects);
    assert_eq!(observed.returned, result.returned);
    if mask == 3 {
        let disabled = session.execute(&ExecutionRequest {
            host_grants: grants,
            ..request
        });
        assert_eq!(disabled.status, Unsupported);
        assert!(disabled.effects.is_empty() && disabled.returned.is_empty());
    }
    let (status, effects) = match mask {
        0 => (Unsupported, vec![]),
        1 => (InvalidRequest, vec!["audit"]),
        2 => (InvalidRequest, vec![]),
        3 => (Returned, vec!["audit", "review"]),
        _ => unreachable!(),
    };
    assert_eq!(
        result.status, status,
        "mask {mask} failure {:?}",
        result.failure
    );
    assert_eq!(
        result
            .effects
            .iter()
            .map(|e| e.capability.as_str())
            .collect::<Vec<_>>(),
        effects
    );
    assert!(
        result
            .effects
            .iter()
            .all(|e| e.kind == "sha256_digest" && e.target == "sha256_digest")
    );
    if mask == 3 {
        assert_eq!(
            result.returned,
            vec![bytes(&Sha256::digest(Sha256::digest(data)))]
        );
    } else {
        assert!(result.returned.is_empty());
    }
}

#[test]
fn revoke_and_restore_on_same_session() {
    for backend in [
        "mncs-research-bytecode",
        "mncs-portable-wasm-mvp",
        "mncs-c11",
        "mncs-llvm-ir",
        "mncs-cranelift",
    ] {
        let artifact = artifact(backend);
        let session = BackendExecutionSession::new(&artifact);
        assert!(
            session.reused(),
            "{backend} fell back to one-shot execution"
        );
        for mask in [3, 0, 1, 2, 3, 1, 0, 3] {
            exercise(&session, 0x80, mask);
        }
        eprintln!("{backend} retained session passed");
    }
}

#[test]
fn concurrent_jit_sessions_isolate_arenas_and_authority() {
    let artifact = artifact("mncs-cranelift");
    let start = std::sync::Barrier::new(2);
    std::thread::scope(|scope| {
        for lane in 0..2u8 {
            let artifact = &artifact;
            let start = &start;
            scope.spawn(move || {
                start.wait();
                let session = BackendExecutionSession::new(artifact);
                assert!(session.reused());
                for i in 0..64u8 {
                    exercise(&session, lane * 128 + i, (i + lane) % 4);
                }
            });
        }
    });
}

// Fixed-work scaling probe. Timing is informational, correctness is mandatory.
#[test]
#[ignore = "run explicitly with --release --ignored --nocapture"]
fn retained_jit_throughput() {
    use std::sync::mpsc;
    use std::time::{Duration, Instant};
    const CALLS: usize = 16384;
    let artifact = artifact("mncs-cranelift");
    let cases: Vec<_> = (0..=255u8)
        .map(|salt| {
            let data = [salt, 0, 255];
            let (request, grants) = paired_request(&data, 3);
            (
                request.with_host_grants(&grants),
                bytes(&Sha256::digest(Sha256::digest(data))),
            )
        })
        .collect();
    let trial = |workers: usize| {
        std::thread::scope(|scope| {
            let (ready_tx, ready_rx) = mpsc::channel();
            let (done_tx, done_rx) = mpsc::channel();
            let setup = Instant::now();
            for lane in 0..workers {
                let artifact = &artifact;
                let cases = &cases;
                let ready = ready_tx.clone();
                let done = done_tx.clone();
                scope.spawn(move || {
                    let session = BackendExecutionSession::new(artifact);
                    assert!(session.reused());
                    let check = |i: usize| {
                        let (request, expected) = &cases[i % cases.len()];
                        let result = session.execute(request);
                        assert_eq!(result.status, ExecutionStatus::Returned);
                        assert_eq!(result.returned.as_slice(), std::slice::from_ref(expected));
                        assert_eq!(result.effects.len(), 2);
                        assert_eq!(result.effects[0].capability, "audit");
                        assert_eq!(result.effects[1].capability, "review");
                    };
                    for i in 0..cases.len() {
                        check(i);
                    }
                    let (start, go) = mpsc::channel();
                    ready.send(start).unwrap();
                    drop(ready);
                    go.recv().unwrap();
                    let mut count = 0;
                    for i in (lane..CALLS).step_by(workers) {
                        check(i);
                        count += 1;
                    }
                    done.send(count).unwrap();
                });
            }
            drop(ready_tx);
            drop(done_tx);
            let starts: Vec<_> = ready_rx.into_iter().collect();
            assert_eq!(starts.len(), workers);
            let cold = setup.elapsed();
            let start = Instant::now();
            for tx in starts {
                tx.send(()).unwrap();
            }
            let mut total = 0;
            for _ in 0..workers {
                total += done_rx.recv_timeout(Duration::from_secs(60)).unwrap();
            }
            let warm = start.elapsed();
            assert_eq!(total, CALLS);
            (cold.as_secs_f64(), warm.as_secs_f64())
        })
    };
    let widths = [1, 2, 4, 8];
    let mut samples = [const { Vec::new() }; 4];
    for round in 0..4 {
        for offset in 0..4 {
            let index = (round + offset) % 4;
            let (setup, elapsed) = trial(widths[index]);
            println!(
                "round={round} workers={} setup_warmup_ms={:.3} timed_ms={:.3} calls={CALLS}",
                widths[index],
                setup * 1000.,
                elapsed * 1000.
            );
            samples[index].push(elapsed);
        }
    }
    let mut baseline = 0.;
    for (workers, mut times) in widths.into_iter().zip(samples) {
        times.sort_by(f64::total_cmp);
        let median = (times[1] + times[2]) / 2.;
        if workers == 1 {
            baseline = median;
        }
        println!(
            "workers={workers} median_ms={:.3} calls_per_second={:.0} speedup={:.2}",
            median * 1000.,
            CALLS as f64 / median,
            baseline / median
        );
    }
}
