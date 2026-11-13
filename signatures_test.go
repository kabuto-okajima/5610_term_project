package main

import (
	"crypto/ed25519"
	"crypto/rand"
	"testing"
)

func testKeys(t *testing.T) (map[string]ed25519.PublicKey, map[string]ed25519.PrivateKey) {
	t.Helper()
	public := make(map[string]ed25519.PublicKey)
	private := make(map[string]ed25519.PrivateKey)
	for i := 0; i < nodeCount; i++ {
		id := string(rune('A' + i))
		var err error
		public[id], private[id], err = ed25519.GenerateKey(rand.Reader)
		if err != nil {
			t.Fatal(err)
		}
	}
	return public, private
}

func TestCountDistinctSignaturesPerEvent(t *testing.T) {
	signers, keys := testKeys(t)
	collected := make(map[string]map[string]bool)
	transitions := make(map[string]int)
	for i := 0; i < nodeCount; i++ {
		id := string(rune('A' + i))
		for _, event := range []string{"event-1", "event-2"} {
			vote := eventSignature{Event: event, Signer: id, Signature: ed25519.Sign(keys[id], []byte(event))}
			count, err := countSignature(signers, collected, vote)
			if err != nil || count != i+1 {
				t.Fatalf("%s signing %s: count=%d, error=%v, want %d", id, event, count, err, i+1)
			}
			if count == quorumSize {
				transitions[event]++
			}
			if count, err := countSignature(signers, collected, vote); err != nil || count != 0 {
				t.Fatalf("duplicate counted: count=%d, error=%v", count, err)
			}
		}
	}
	if transitions["event-1"] != 1 || transitions["event-2"] != 1 {
		t.Fatal("expected one quorum transition per event")
	}
}

func TestRejectInvalidSignatures(t *testing.T) {
	signers, keys := testKeys(t)
	signature := ed25519.Sign(keys["A"], []byte("event-1"))
	cases := map[string]eventSignature{
		"unknown signer":    {Event: "event-1", Signer: "Z", Signature: signature},
		"changed event":     {Event: "event-2", Signer: "A", Signature: signature},
		"wrong signing key": {Event: "event-1", Signer: "B", Signature: signature},
		"missing signature": {Event: "event-1", Signer: "A"},
	}
	for name, vote := range cases {
		t.Run(name, func(t *testing.T) {
			collected := make(map[string]map[string]bool)
			count, err := countSignature(signers, collected, vote)
			if err == nil || count != 0 || len(collected) != 0 {
				t.Fatalf("invalid vote changed the counter: count=%d, error=%v, collected=%v", count, err, collected)
			}
		})
	}
}
