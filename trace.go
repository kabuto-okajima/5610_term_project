package main

import (
	"encoding/json"
	"os"
	"sync"
	"time"

	pubsub "github.com/libp2p/go-libp2p-pubsub"
	"github.com/libp2p/go-libp2p/core/peer"
	"github.com/libp2p/go-libp2p/core/protocol"
)

// Kinds of trace rows.
const (
	kindPublish   = "publish" // this node calls Publish
	kindFirst     = "first"   // first copy of a message arrives
	kindDuplicate = "dup"     // a later copy of the same message arrives
	kindControl   = "control" // an incoming RPC carries control entries (counts only)
)

// traceRow is one GossipSub event that this node can observe locally. From is the peer that
// sent the copy and Src the original publisher.
type traceRow struct {
	T      int64  `json:"t"`
	Kind   string `json:"kind"`
	From   string `json:"from,omitempty"`
	Src    string `json:"src,omitempty"`
	IHave  int    `json:"ihave,omitempty"`
	IWant  int    `json:"iwant,omitempty"`
	Graft  int    `json:"graft,omitempty"`
	Prune  int    `json:"prune,omitempty"`
	IDWant int    `json:"idontwant,omitempty"`
	Size   int    `json:"size,omitempty"`
}

type recorder struct {
	mu   sync.Mutex
	rows []traceRow
}

func (r *recorder) add(row traceRow) {
	row.T = time.Now().UnixNano()
	r.mu.Lock()
	r.rows = append(r.rows, row)
	r.mu.Unlock()
}

func (r *recorder) write(path string) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	data, err := json.Marshal(r.rows)
	if err != nil {
		return err
	}
	return os.WriteFile(path, data, 0644)
}

func (r *recorder) message(kind string, msg *pubsub.Message) {
	r.add(traceRow{Kind: kind, From: msg.ReceivedFrom.String(), Src: msg.GetFrom().String()})
}

// ValidateMessage fires once per message, right after it is marked as seen, so it records the
// first copy. DuplicateMessage fires for every later copy. The remaining RawTracer hooks are unused.
func (r *recorder) ValidateMessage(msg *pubsub.Message)  { r.message(kindFirst, msg) }
func (r *recorder) DuplicateMessage(msg *pubsub.Message) { r.message(kindDuplicate, msg) }
func (r *recorder) RecvRPC(rpc *pubsub.RPC) {
	c := rpc.GetControl()
	if c == nil {
		return
	}
	r.add(traceRow{Kind: kindControl, IHave: len(c.GetIhave()), IWant: len(c.GetIwant()),
		Graft: len(c.GetGraft()), Prune: len(c.GetPrune()), IDWant: len(c.GetIdontwant())})
}
func (r *recorder) AddPeer(peer.ID, protocol.ID)          {}
func (r *recorder) RemovePeer(peer.ID)                    {}
func (r *recorder) Join(string)                           {}
func (r *recorder) Leave(string)                          {}
func (r *recorder) Graft(peer.ID, string)                 {}
func (r *recorder) Prune(peer.ID, string)                 {}
func (r *recorder) DeliverMessage(*pubsub.Message)        {}
func (r *recorder) RejectMessage(*pubsub.Message, string) {}
func (r *recorder) ThrottlePeer(peer.ID)                  {}
func (r *recorder) SendRPC(*pubsub.RPC, peer.ID)          {}
func (r *recorder) DropRPC(*pubsub.RPC, peer.ID)          {}
func (r *recorder) UndeliverableMessage(*pubsub.Message)  {}
