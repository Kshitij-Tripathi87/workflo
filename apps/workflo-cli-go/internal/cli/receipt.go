package cli

import (
	"bytes"
	"crypto/ed25519"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
)

const receiptType = "application/vnd.workflo.receipt.v5+json"
const maxReceiptBytes = 1024 * 1024

var errReceipt = errors.New("invalid v5 receipt")

type parsedReceipt struct {
	RunID     string `json:"run_id"`
	AttemptID string `json:"attempt_id"`
	Version   int    `json:"receipt_version"`
	Signer    struct {
		KeyID       string `json:"key_id"`
		Fingerprint string `json:"public_key_fingerprint"`
		Algorithm   string `json:"algorithm"`
	} `json:"signer_identity"`
	body      []byte
	signature []byte
}

func parseReceipt(raw []byte) (parsedReceipt, error) {
	var header struct {
		Envelope json.RawMessage `json:"envelope"`
	}
	if json.Unmarshal(raw, &header) != nil {
		return parsedReceipt{}, errReceipt
	}
	if len(header.Envelope) != 0 {
		raw = header.Envelope // The Python v5 file format wraps the envelope.
	}
	var envelope struct {
		Type       string `json:"payload_type"`
		Payload    string `json:"payload"`
		Signatures []struct {
			KeyID string `json:"keyid"`
			Value string `json:"sig"`
		} `json:"signatures"`
	}
	if json.Unmarshal(raw, &envelope) != nil || envelope.Type != receiptType || len(envelope.Signatures) != 1 {
		return parsedReceipt{}, errReceipt
	}
	body, err := base64.StdEncoding.Strict().DecodeString(envelope.Payload)
	var receipt parsedReceipt
	if err != nil || json.Unmarshal(body, &receipt) != nil || receipt.Version != 5 ||
		!identifier.MatchString(receipt.RunID) || !identifier.MatchString(receipt.AttemptID) ||
		receipt.Signer.Algorithm != "ed25519" || !shaDigest.MatchString(receipt.Signer.Fingerprint) ||
		!identifier.MatchString(receipt.Signer.KeyID) || receipt.Signer.KeyID != envelope.Signatures[0].KeyID {
		return parsedReceipt{}, errReceipt
	}
	signature, err := base64.StdEncoding.Strict().DecodeString(envelope.Signatures[0].Value)
	if err != nil || len(signature) != ed25519.SignatureSize {
		return parsedReceipt{}, errReceipt
	}
	receipt.body, receipt.signature = body, signature
	return receipt, nil
}

func verifySignature(receipt parsedReceipt, publicKeyPEM []byte) bool {
	public := decodePublicKey(publicKeyPEM)
	if public == nil || receipt.Signer.Fingerprint != digestBytes(public) {
		return false
	}
	message := fmt.Appendf(nil, "DSSEv1 %d %s %d ", len(receiptType), receiptType, len(receipt.body))
	return ed25519.Verify(public, append(message, receipt.body...), receipt.signature)
}

func decodePublicKey(publicKeyPEM []byte) ed25519.PublicKey {
	block, rest := pem.Decode(publicKeyPEM)
	if block == nil || block.Type != "PUBLIC KEY" || len(bytes.TrimSpace(rest)) != 0 {
		return nil
	}
	key, err := x509.ParsePKIXPublicKey(block.Bytes)
	public, ok := key.(ed25519.PublicKey)
	if err != nil || !ok {
		return nil
	}
	return public
}

func digestBytes(data []byte) string { return fmt.Sprintf("sha256:%x", sha256.Sum256(data)) }

func readFile(path string, limit int64) ([]byte, error) {
	info, err := os.Stat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() > limit {
		return nil, errReceipt
	}
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, limit+1))
	if err != nil || int64(len(data)) > limit {
		return nil, errReceipt
	}
	return data, nil
}

func writeNewFile(path string, data []byte) error {
	file, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	_, err = file.Write(data)
	if err := errors.Join(err, file.Close()); err != nil {
		_ = os.Remove(path)
		return err
	}
	return nil
}

func verifyCommand(args []string, out, errOut io.Writer) int {
	const usage = "Usage: workflo verify --offline --receipt <file> --trust-key <Ed25519 PEM> (--signature-only | --evidence <bundle> --observer-key <Ed25519 PEM>) [--json]"
	flags := flag.NewFlagSet("verify", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	offline := flags.Bool("offline", false, "")
	signatureOnly := flags.Bool("signature-only", false, "")
	machine := flags.Bool("json", false, "")
	receiptPath := flags.String("receipt", "", "")
	keyPath := flags.String("trust-key", "", "")
	bundlePath := flags.String("evidence", "", "")
	observerPath := flags.String("observer-key", "", "")
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		if _, err := fmt.Fprintln(out, usage); err != nil {
			return liveError(errOut, 0, err, false)
		}
		return 0
	}
	if flags.Parse(args) != nil || flags.NArg() != 0 || !*offline || *receiptPath == "" || *keyPath == "" ||
		(*signatureOnly && (*bundlePath != "" || *observerPath != "")) || (!*signatureOnly && (*bundlePath == "" || *observerPath == "")) {
		fmt.Fprintln(errOut, usage)
		return ConfigurationError
	}
	raw, receiptErr := readFile(*receiptPath, maxReceiptBytes)
	key, keyErr := readFile(*keyPath, 16384)
	receipt, parseErr := parseReceipt(raw)
	if receiptErr != nil || keyErr != nil || parseErr != nil || !verifySignature(receipt, key) {
		fmt.Fprintln(errOut, "error: receipt signature verification failed")
		return 4
	}
	var qa string
	if !*signatureOnly {
		bundle, bundleErr := readFile(*bundlePath, maxEvidenceBytes)
		observer, observerErr := readFile(*observerPath, 16384)
		if bundleErr != nil || observerErr != nil || !verifyEvidence(receipt, bundle, observer) {
			fmt.Fprintln(errOut, "error: receipt evidence verification failed")
			return 4
		}
		var outcome struct {
			Outcome verificationOutcome `json:"outcome"`
		}
		_ = json.Unmarshal(receipt.body, &outcome) // The verified bundle check already parsed the payload.
		qa = outcome.Outcome.QA
	}
	var err error
	if *machine {
		result := map[string]any{"run_id": receipt.RunID, "attempt_id": receipt.AttemptID,
			"signature_verified": true, "evidence_verified": !*signatureOnly}
		if qa != "" {
			result["qa_verdict"] = qa
		}
		err = json.NewEncoder(out).Encode(result)
	} else if !*signatureOnly {
		_, err = fmt.Fprintf(out, "Receipt signature, evidence bundle, and independent observation verified. QA verdict %s.\n", qa)
	} else {
		_, err = fmt.Fprintln(out, "Receipt signature verified. Evidence and teardown still require independent verification.")
	}
	if err != nil {
		return liveError(errOut, 0, err, false)
	}
	if qa == "fail" || qa == "inconclusive" {
		return 1
	}
	return 0
}
