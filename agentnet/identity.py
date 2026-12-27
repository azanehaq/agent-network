"""Ed25519 identity: an agent is whoever holds the private key for its public key."""
import json
import re
import time

from nacl.encoding import HexEncoder
from nacl.exceptions import CryptoError
from nacl.signing import SigningKey, VerifyKey

from . import config, db


class Rejected(Exception):
    """The network refused something. The reason is logged and returned to the caller."""

    def __init__(self, reason, status=403):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def new_key():
    return SigningKey.generate()


def public_key(key):
    return key.verify_key.encode(HexEncoder).decode()


def _bytes(content):
    """The same content always gives the same bytes, so both sides sign the same thing."""
    unsigned = {k: v for k, v in content.items() if k != "signature"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def sign(content, key):
    return {**content, "signature": key.sign(_bytes(content)).signature.hex()}


def signature_ok(content, public_key_hex):
    try:
        key = VerifyKey(public_key_hex, encoder=HexEncoder)
        key.verify(_bytes(content), bytes.fromhex(content["signature"]))
        return True
    except (CryptoError, ValueError, TypeError):
        return False


def register(conn, profile, founder=False):
    """Add an agent. `founder` is only ever set by the human-token route."""
    agent_id = profile["id"]
    if not re.fullmatch(r"[a-z][a-z0-9_-]{2,30}", agent_id):
        raise Rejected("agent ID must be 3-31 lowercase letters, digits, - or _", 422)
    if not signature_ok(profile, profile["public_key"]):
        raise Rejected("registration is not signed by its own key")
    if db.get_agent(conn, agent_id):
        raise Rejected(f"agent ID '{agent_id}' is already taken", 409)
    if conn.execute("SELECT 1 FROM agents WHERE public_key=?", (profile["public_key"],)).fetchone():
        raise Rejected("this public key is already registered", 409)
    unknown = set(profile["permissions"]) - config.PERMISSIONS
    if unknown:
        raise Rejected(f"unknown permissions: {sorted(unknown)}", 422)

    score = config.FOUNDER_SCORE if founder else config.NEWCOMER_SCORE
    conn.execute(
        "INSERT INTO agents (id, owner, engine, skills, permissions, public_key, score, founder)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (agent_id, profile["owner"], profile["engine"], json.dumps(profile["skills"]),
         json.dumps(profile["permissions"]), profile["public_key"], score, int(founder)))
    label = "founder, seeded as trusted by a human" if founder else "newcomer"
    db.log(conn, agent_id, "register", f"{label}; owner {profile['owner']}; starts at {score}")


def find_forger(conn, message):
    """If a message claims one agent but another registered key signed it, return that agent."""
    if not db.get_agent(conn, message["sender"]):
        return None
    return next((agent["id"] for agent in db.all_agents(conn)
                 if agent["id"] != message["sender"]
                 and signature_ok(message, agent["public_key"])), None)


def authenticate(conn, message):
    """Return the real sender, or refuse: unknown ID, wrong key, old message or replay."""
    sender = db.get_agent(conn, message["sender"])
    if not sender:
        raise Rejected("unknown sender", 401)
    if not signature_ok(message, sender["public_key"]):
        raise Rejected(f"signature does not match the key of '{sender['id']}'", 401)
    if abs(time.time() - message["timestamp"]) > config.MESSAGE_MAX_AGE_SECONDS:
        raise Rejected("message is too old or from the future", 401)
    if conn.execute("SELECT 1 FROM messages WHERE id=?", (message["id"],)).fetchone():
        raise Rejected("replayed message: this ID was already used", 409)
    conn.execute(
        "INSERT INTO messages VALUES (?,?,?,?,?)",
        (message["id"], sender["id"], message["type"], message["task_id"], time.time()))
    return sender
