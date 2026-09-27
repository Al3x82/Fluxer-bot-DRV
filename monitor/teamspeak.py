import socket
import time


def ts_unescape(value):
    replacements = [
        ("\\s", " "),
        ("\\p", "|"),
        ("\\/", "/"),
        ("\\n", "\n"),
        ("\\r", "\r"),
        ("\\t", "\t"),
        ("\\\\", "\\"),
    ]
    for old, new in replacements:
        value = value.replace(old, new)
    return value


def ts_split_rows(line):
    rows, current, escaped = [], "", False
    for char in line:
        if escaped:
            current += char
            escaped = False
            continue
        if char == "\\":
            current += char
            escaped = True
            continue
        if char == "|":
            rows.append(current)
            current = ""
            continue
        current += char
    if current:
        rows.append(current)
    return rows


def ts_parse_row(row):
    fields, current, escaped, tokens = {}, "", False, []
    for char in row:
        if escaped:
            current += char
            escaped = False
            continue
        if char == "\\":
            current += char
            escaped = True
            continue
        if char == " ":
            if current:
                tokens.append(current)
                current = ""
        else:
            current += char
    if current:
        tokens.append(current)

    for token in tokens:
        if "=" in token:
            key, value = token.split("=", 1)
            fields[key] = ts_unescape(value)
    return fields


def ts_parse_response(data):
    text = data.decode("utf-8", errors="replace")
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("TS3") or line.startswith("Welcome"):
            continue
        if line.startswith("error "):
            continue
        for row in ts_split_rows(line):
            parsed = ts_parse_row(row)
            if parsed:
                rows.append(parsed)
    return rows


def ts_command(sock, command):
    sock.sendall((command + "\n").encode())
    data = b""
    while True:
        chunk = sock.recv(65535)
        if not chunk:
            break
        data += chunk
        if b"error id=" in data:
            break
    return data


def ts_read_welcome(sock):
    data = b""
    while True:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
        if b"\n" in data:
            break
    return data


def _validated(response, command):
    text = response.decode("utf-8", errors="replace")
    if "error id=0" not in text:
        raise RuntimeError(f"{command} fallito: {text[-500:]}")
    return ts_parse_response(response)


def check_teamspeak(host, query_port, voice_port, timeout=5):
    start = time.monotonic()
    sock = None

    try:
        sock = socket.create_connection((host, query_port), timeout=timeout)
        sock.settimeout(timeout)
        ts_read_welcome(sock)

        _validated(ts_command(sock, f"use port={voice_port}"), "use port")
        server_rows = _validated(ts_command(sock, "serverinfo"), "serverinfo")
        if not server_rows:
            raise RuntimeError("Nessun dato ricevuto da serverinfo")

        serverinfo = server_rows[0]
        channels = _validated(ts_command(sock, "channellist"), "channellist")
        raw_users = _validated(ts_command(sock, "clientlist"), "clientlist")

        channel_map = {}
        for channel in channels:
            cid = channel.get("cid")
            if cid:
                channel_map[cid] = channel.get("channel_name") or "N/D"

        users = []
        for user in raw_users:
            if user.get("client_type") == "1":
                continue

            cid = user.get("cid")
            users.append({
                "nickname": user.get("client_nickname") or "N/D",
                "cid": cid,
                "channel": channel_map.get(cid, "N/D"),
            })

        users.sort(
            key=lambda x: (
                x["channel"].lower(),
                x["nickname"].lower(),
            )
        )

        real_rooms = [
            c for c in channels
            if not (c.get("channel_name", "").startswith("[*spacer"))
        ]

        return {
            "online": True,
            "players": len(users),
            "channels": len(real_rooms),
            "server_name": serverinfo.get("virtualserver_name"),
            "latency": round((time.monotonic() - start) * 1000),
            "users": users,
            "total_clients": serverinfo.get("virtualserver_clientsonline"),
            "query_clients": serverinfo.get("virtualserver_queryclientsonline"),
            "total_channels": serverinfo.get("virtualserver_channelsonline"),
            "parsed_channels": len(channels),
        }

    except Exception as exc:
        return {"online": False, "error": str(exc)}

    finally:
        if sock:
            try:
                sock.close()
            except Exception:
                pass
