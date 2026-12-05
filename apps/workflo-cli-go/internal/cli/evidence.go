package cli

import (
	"bytes"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
)

const maxEvidenceBytes = 64 * 1024

type bundleDocument struct {
	Format      string          `json:"format"`
	Worker      json.RawMessage `json:"worker"`
	Independent json.RawMessage `json:"independent"`
}

type evidenceScope struct {
	Organization string `json:"organization_id"`
	Project      string `json:"project_id"`
	Run          string `json:"run_id"`
	Attempt      string `json:"attempt_id"`
	Sandbox      string `json:"sandbox_id"`
}

func evidenceRun(raw []byte) string {
	var bundle bundleDocument
	var scope evidenceScope
	if json.Unmarshal(raw, &bundle) != nil || bundle.Format != "m1-verified-evidence-v1" ||
		json.Unmarshal(bundle.Worker, &scope) != nil || !runID.MatchString(scope.Run) {
		return ""
	}
	return scope.Run
}

func verifyEvidence(receipt parsedReceipt, raw, observerPEM []byte) bool {
	var signed struct {
		evidenceScope
		Manifest   string `json:"evidence_manifest_digest"`
		Ledger     string `json:"evidence_ledger_root"`
		Chain      int    `json:"evidence_chain_version"`
		Checkpoint int    `json:"evidence_ledger_checkpoint"`
		Finding    string `json:"finding_summary_digest"`
		Policy     string `json:"execution_policy_digest"`
		Started    string `json:"execution_started_at"`
		Completed  string `json:"execution_completed_at"`
		Runtime    struct {
			Type   string `json:"runtime_type"`
			Image  string `json:"runtime_image_digest"`
			Kernel string `json:"guest_kernel_digest"`
			Rootfs string `json:"guest_rootfs_digest"`
		} `json:"runtime"`
		Source struct {
			Provider string `json:"provider"`
			URL      string `json:"url"`
			Commit   string `json:"commit"`
			Snapshot string `json:"snapshot_digest"`
		} `json:"source"`
		Outcome  verificationOutcome `json:"outcome"`
		Teardown json.RawMessage     `json:"teardown_verification"`
	}
	var bundle bundleDocument
	if json.Unmarshal(receipt.body, &signed) != nil || signed.Manifest != digestBytes(raw) ||
		signed.Chain != 2 || signed.Checkpoint != 2 || signed.Runtime.Type != "microvm" ||
		json.Unmarshal(raw, &bundle) != nil || bundle.Format != "m1-verified-evidence-v1" ||
		signed.Ledger != evidenceLedger(bundle) {
		return false
	}
	var worker struct {
		evidenceScope
		Format     string `json:"format"`
		Runner     string `json:"runner_id"`
		Repository string `json:"repository"`
		Commit     string `json:"commit"`
		Policy     string `json:"policy_digest"`
		Image      string `json:"image_digest"`
		Kernel     string `json:"kernel_digest"`
		Rootfs     string `json:"rootfs_digest"`
		Started    string `json:"started_at"`
		Completed  string `json:"completed_at"`
		Guest      struct {
			Result json.RawMessage `json:"workload_result"`
		} `json:"guest"`
	}
	if json.Unmarshal(bundle.Worker, &worker) != nil || worker.Format != "m1-worker-evidence-v1" ||
		worker.evidenceScope != signed.evidenceScope || !identifier.MatchString(worker.Runner) ||
		worker.Policy != signed.Policy || worker.Image != signed.Runtime.Image || worker.Kernel != signed.Runtime.Kernel ||
		worker.Rootfs != signed.Runtime.Rootfs || worker.Started != signed.Started || worker.Completed != signed.Completed ||
		signed.Source.Provider != "github" || signed.Source.URL != "https://github.com/"+worker.Repository ||
		worker.Commit != signed.Source.Commit || signed.Finding != digestBytes(worker.Guest.Result) {
		return false
	}
	var result struct {
		ExitCode *int `json:"exit_code"`
		Source   struct {
			Artifact string `json:"artifact_digest"`
		} `json:"source"`
	}
	if json.Unmarshal(worker.Guest.Result, &result) != nil || result.ExitCode == nil ||
		*result.ExitCode < 0 || *result.ExitCode > 5 || result.Source.Artifact != signed.Source.Snapshot ||
		signed.Outcome.Execution != "completed" || signed.Outcome.Trust != "verified_clean" {
		return false
	}
	qa := "inconclusive"
	switch *result.ExitCode {
	case 0:
		qa = "pass"
	case 1:
		qa = "fail"
	}
	return signed.Outcome.QA == qa && verifyObserver(bundle, worker.Runner, signed.Teardown, receipt.Signer.Fingerprint, observerPEM)
}

func evidenceLedger(bundle bundleDocument) string {
	root := digestBytes([]byte("workflo:evidence:genesis:v1"))
	for i, object := range []json.RawMessage{bundle.Worker, bundle.Independent} {
		record, _ := json.Marshal(map[string]any{"artifact_digest": digestBytes(object), "prev_hash": root, "seq": i + 1, "v": 2})
		root = digestBytes(record)
	}
	return root
}

func verifyObserver(bundle bundleDocument, runner string, teardown json.RawMessage, signerFingerprint string, pem []byte) bool {
	var envelope struct {
		Observation json.RawMessage `json:"observation"`
		Key         string          `json:"key_id"`
		Signature   string          `json:"signature"`
	}
	var observation struct {
		Worker         string          `json:"worker_digest"`
		Runner         string          `json:"runner_id"`
		Runtime        string          `json:"runtime"`
		KVM            bool            `json:"kvm_verified"`
		Jailer         bool            `json:"jailer_verified"`
		Source         bool            `json:"source_verified"`
		Guest          bool            `json:"guest_identity_verified"`
		Egress         bool            `json:"egress_denied"`
		ResourceLimits bool            `json:"resource_limits_verified"`
		Teardown       json.RawMessage `json:"teardown"`
	}
	public := decodePublicKey(pem)
	if public == nil || digestBytes(public) == signerFingerprint || json.Unmarshal(bundle.Independent, &envelope) != nil ||
		envelope.Key != digestBytes(public) || json.Unmarshal(envelope.Observation, &observation) != nil ||
		observation.Worker != digestBytes(bundle.Worker) || observation.Runner != runner || observation.Runtime != "microvm" ||
		!observation.KVM || !observation.Jailer || !observation.Source || !observation.Guest || !observation.Egress ||
		!observation.ResourceLimits || !bytes.Equal(observation.Teardown, teardown) || len(teardown) == 0 {
		return false
	}
	signature, err := base64.StdEncoding.Strict().DecodeString(envelope.Signature)
	return err == nil && ed25519.Verify(public, append([]byte("workflo-m1-kvm-observation-v1\x00"), envelope.Observation...), signature)
}
