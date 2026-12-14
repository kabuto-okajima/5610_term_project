package main

import (
	"crypto/ed25519"
	"crypto/rand"
	"encoding/json"
	"fmt"
	"os"
)

const (
	nodeCount  = 19
	quorumSize = 13
)

type eventSignature struct {
	Event     string `json:"event"`
	Signer    string `json:"signer"`
	Signature []byte `json:"signature"`
	Payload   []byte `json:"payload,omitempty"` // random padding (-pad) to emulate large messages
}

// The keys here are used to sign and verify messages.
func createKeys() error {
	// Refuse to overwrite an existing set of keys.
	if err := os.Mkdir("keys", 0700); err != nil {
		return err
	}
	signers := make(map[string]ed25519.PublicKey)
	for i := 0; i < nodeCount; i++ {
		id := string(rune('A' + i))
		publicKey, privateKey, err := ed25519.GenerateKey(rand.Reader)
		if err != nil {
			return err
		}
		if err := os.WriteFile("keys/"+id+".key", privateKey, 0600); err != nil {
			return err
		}
		signers[id] = publicKey
	}
	data, err := json.MarshalIndent(signers, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile("keys/signers.json", data, 0644)
}

func loadKeys(id string) (ed25519.PrivateKey, map[string]ed25519.PublicKey, error) {
	key, err := os.ReadFile("keys/" + id + ".key")
	if err != nil {
		return nil, nil, err
	}
	data, err := os.ReadFile("keys/signers.json")
	if err != nil {
		return nil, nil, err
	}
	var signers map[string]ed25519.PublicKey
	if err := json.Unmarshal(data, &signers); err != nil {
		return nil, nil, err
	}
	if len(key) != ed25519.PrivateKeySize || len(signers) != nodeCount {
		return nil, nil, fmt.Errorf("expected one private key and %d authorized signers", nodeCount)
	}
	for signer, publicKey := range signers {
		if len(publicKey) != ed25519.PublicKeySize {
			return nil, nil, fmt.Errorf("invalid public key for %s", signer)
		}
	}
	privateKey := ed25519.PrivateKey(key)
	if !privateKey.Public().(ed25519.PublicKey).Equal(signers[id]) {
		return nil, nil, fmt.Errorf("private key does not match signer %s", id)
	}
	return privateKey, signers, nil
}

// Count only distinct authorized signatures. Zero means this signer was already counted.
func countSignature(signers map[string]ed25519.PublicKey, collected map[string]map[string]bool, vote eventSignature) (int, error) {
	publicKey, known := signers[vote.Signer]
	if !known || len(publicKey) != ed25519.PublicKeySize {
		return 0, fmt.Errorf("unknown signer %q", vote.Signer)
	}
	if !ed25519.Verify(publicKey, []byte(vote.Event), vote.Signature) {
		return 0, fmt.Errorf("invalid signature from %s", vote.Signer)
	}
	if collected[vote.Event] == nil {
		collected[vote.Event] = make(map[string]bool)
	}
	if collected[vote.Event][vote.Signer] {
		return 0, nil
	}
	collected[vote.Event][vote.Signer] = true
	return len(collected[vote.Event]), nil
}
