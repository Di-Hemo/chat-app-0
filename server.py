import socket
import threading
import os
import datetime
import random 

HOST = '0.0.0.0'
PORT = 5555
UPLOAD_DIR = "server_files"
MAX_FILE_SIZE = 150 * 1024 

os.makedirs(UPLOAD_DIR, exist_ok=True)

clients = {}
lock = threading.Lock()

rps_rooms = {}
rps_waiting = None 

guess_game_secret = None
guess_game_active = False


def send_msg(sock, msg: str):
    try:
        sock.sendall((msg + "\n").encode())
    except Exception:
        pass


def broadcast(msg: str, exclude=None):
    with lock:
        for s in list(clients):
            if s != exclude:
                send_msg(s, msg)


def get_username(sock):
    return clients.get(sock, "Unknown")


def register_client(sock):
    send_msg(sock, "WELCOME! Enter your username:")
    username = sock.recv(1024).decode().strip()
    with lock:
        clients[sock] = username
    broadcast(f"[SERVER] >>> {username} has joined the chat!", exclude=sock)
    send_msg(sock, f"[SERVER] Registered as '{username}'. Type /help for commands.")
    return username


RPS_WINS = {"rock": "scissors", "scissors": "paper", "paper": "rock"}

def rps_join(sock):
    global rps_waiting
    with lock:
        if rps_waiting is None:
            rps_waiting = sock
            send_msg(sock, "[RPS] Waiting for an opponent… (type /rps_cancel to cancel)")
            return
        opponent = rps_waiting
        rps_waiting = None
        room_id = id(sock)
        rps_rooms[room_id] = {
            "players": [opponent, sock],
            "scores":  [0, 0],
            "round":   0,
            "choices": {}
        }
    p1 = get_username(opponent)
    p2 = get_username(sock)
    send_msg(opponent,f"[RPS] Game started! You vs {p2}. Best of 5 (first to 3 wins).")
    send_msg(sock,f"[RPS] Game started! You vs {p1}. Best of 5 (first to 3 wins).")
    rps_prompt_round(room_id)


def rps_cancel(sock):
    global rps_waiting
    with lock:
        if rps_waiting == sock:
            rps_waiting = None
            send_msg(sock, "[RPS] Cancelled. You left the queue.")
        else:
            send_msg(sock, "[RPS] You are not in the queue.")


def rps_prompt_round(room_id):
    room = rps_rooms.get(room_id)
    if not room:
        return
    room["round"] += 1
    room["choices"] = {}
    for s in room["players"]:
        send_msg(s,f"[RPS] Round {room['round']} — choose: /rock , /paper , or /scissors")


def rps_submit(sock, choice):
    room_id = None
    for r_id, room_data in rps_rooms.items():
        if sock in room_data["players"]:
            room_id = r_id
            break

    if room_id is None:
        send_msg(sock,"[RPS] You are not in a game. Type /rps to join.")
        return
        
    room = rps_rooms[room_id]
    choice = choice.lower()
    if choice not in RPS_WINS:
        send_msg(sock, "[RPS] Invalid choice. Type: /rock, /paper, or /scissors")
        return
    room["choices"][sock] = choice
    send_msg(sock, f"[RPS] Choice '{choice}' recorded. Waiting for opponent…")
    if len(room["choices"]) == 2:
        _rps_evaluate(room_id)


def _rps_evaluate(room_id):
    room   = rps_rooms[room_id]
    p0, p1 = room["players"]
    c0 = room["choices"].get(p0)
    c1 = room["choices"].get(p1)
    if c0 is None or c1 is None:
        return
    n0 = get_username(p0)
    n1 = get_username(p1)
    result_line = f"[RPS] Round {room['round']}: {n0} chose {c0}  |  {n1} chose {c1}"
    if c0 == c1:
        outcome = "[RPS] It's a TIE! No point awarded."
    elif RPS_WINS[c0] == c1:
        room["scores"][0] += 1
        outcome = f"[RPS] {n0} wins this round! "
    else:
        room["scores"][1] += 1
        outcome = f"[RPS] {n1} wins this round! "
    score_line = f"[RPS] Score → {n0}: {room['scores'][0]}  |  {n1}: {room['scores'][1]}"
    for s in room["players"]:
        send_msg(s, result_line)
        send_msg(s, outcome)
        send_msg(s, score_line)
    if room["scores"][0] >= 3 or room["scores"][1] >= 3:
        winner = p0 if room["scores"][0] >= 3 else p1
        winner_name = get_username(winner)
        for s in room["players"]:
            send_msg(s, f"[RPS] Game over! {winner_name} wins the match!")
            send_msg(s, "[RPS] Type /rps to play again.")
        del rps_rooms[room_id]
    elif room["round"] >= 5:
        for s in room["players"]:
            send_msg(s, "[RPS] 5 rounds played — it's a DRAW overall!")
            send_msg(s, "[RPS] Type /rps to play again.")
        del rps_rooms[room_id]
    else:
        rps_prompt_round(room_id)

def handle_guess_game(sock, text):
    global guess_game_secret, guess_game_active
    username = get_username(sock)
    if text == "/startgame":
        if guess_game_active:
            send_msg(sock, "[GUESS] A game is already running! Use /g <number> to play.")
            return
        guess_game_secret = random.randint(1, 100) 
        guess_game_active = True
        broadcast(f"[GUESS] {username} started a Number Guessing game! Guess the number between 1 and 100 using /g <number>")
        return
    if text.startswith("/g "):
        if not guess_game_active:
            send_msg(sock, "[GUESS] No game is running currently. Type /startgame to start one!")
            return
        try:
            guess = int(text.split(" ", 1)[1].strip())
        except ValueError:
            send_msg(sock, "[GUESS] Please enter a valid number. Example: /g 120")
            return

        if guess == guess_game_secret:
            broadcast(f"[GUESS] CONGRATULATIONS! {username} guessed the correct number ({guess_game_secret}) and WON the game!")
            guess_game_active = False
            guess_game_secret = None
        elif guess < guess_game_secret:
            send_msg(sock, "[GUESS]  Wrong guess! The secret number is HIGHER.")
        else:
            send_msg(sock, "[GUESS]  Wrong guess! The secret number is LOWER.")


def handle_upload(sock):
    send_msg(sock, "[FILE] Enter filename to upload (e.g. photo.jpg):")
    filename = sock.recv(1024).decode().strip()
    send_msg(sock, "[FILE] Enter file size in bytes:")
    try:
        size = int(sock.recv(1024).decode().strip())
    except ValueError:
        send_msg(sock, "[FILE] ERROR: Invalid size.")
        return
    if size > MAX_FILE_SIZE:
        send_msg(sock, f"[FILE] ERROR: File exceeds 150 KB limit ({size} bytes).")
        return
    send_msg(sock, "[FILE] READY — send the file bytes now.")
    data = b""
    while len(data) < size:
        chunk = sock.recv(min(4096, size - len(data)))
        if not chunk:
            break
        data += chunk
    safe_name = f"{get_username(sock)}_{filename}"
    path = os.path.join(UPLOAD_DIR, safe_name)
    with open(path, "wb") as f:
        f.write(data)
    send_msg(sock, f"[FILE] '{filename}' uploaded successfully as '{safe_name}'.")
    broadcast(f"[FILE] {get_username(sock)} uploaded '{filename}'.", exclude=sock)


def handle_download(sock):
    files = os.listdir(UPLOAD_DIR)
    if not files:
        send_msg(sock, "[FILE] No files available on server.")
        return
    listing = "\n".join(f"  {i+1}. {f}" for i, f in enumerate(files))
    send_msg(sock, f"[FILE] Available files:\n{listing}\nEnter the number to download:")
    try:
        choice = int(sock.recv(1024).decode().strip()) - 1
        if choice < 0 or choice >= len(files):
            raise ValueError
    except ValueError:
        send_msg(sock, "[FILE] ERROR: Invalid selection.")
        return
    chosen = files[choice]
    path   = os.path.join(UPLOAD_DIR, chosen)
    size   = os.path.getsize(path)
    send_msg(sock, f"[FILE] Sending '{chosen}' ({size} bytes)…")
    sock.sendall(size.to_bytes(8, "big"))
    with open(path, "rb") as f:
        sock.sendall(f.read())
    send_msg(sock, "[FILE]  Download complete.")


def handle_client(sock, addr):
    print(f"[+] New connection: {addr}")
    try:
        username = register_client(sock)
        while True:
            data = sock.recv(4096)
            if not data:
                break
            text = data.decode().strip()
            if text == "/help":
                help_text = (
                    "\n[HELP] Available commands:\n"
                    "  /users               - list online users\n"
                    "  /rps                 - join Rock-Paper-Scissors game\n"
                    "  /rps_cancel          - leave RPS queue\n"
                    "  /rock, /paper, /scissors - submit choice when playing\n"
                    "  /startgame           - start a new Number Guessing game (1-200)\n"
                    "  /g <number>          - guess the secret number short form\n"
                    "  /upload              - upload a file to server\n"
                    "  /download            - download a file from server\n"
                    "  /time                - get server time\n"
                    "  /quit                - disconnect\n"
                    "  (anything else)      - broadcast chat message\n"
                )
                send_msg(sock, help_text)
            elif text == "/users":
                with lock:
                    user_list = ", ".join(clients.values())
                send_msg(sock, f"[SERVER] Online users: {user_list}")
            elif text == "/rps":
                rps_join(sock)
            elif text == "/rps_cancel":
                rps_cancel(sock)
            elif text.startswith("/startgame") or text.startswith("/g "):
                handle_guess_game(sock, text)
            elif text.startswith("/rps_play ") or text in ("/rock", "/paper", "/scissors"):
                if text.startswith("/rps_play "):
                    choice = text.split(" ", 1)[1].strip()
                else:
                    choice = text[1:]
                rps_submit(sock, choice)
            elif text == "/upload":
                handle_upload(sock)
            elif text == "/download":
                handle_download(sock)
            elif text == "/time":
                now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                send_msg(sock, f"[SERVER] Current server time: {now}")
            elif text == "/quit":
                send_msg(sock, "[SERVER] Goodbye!")
                break
            else:
                broadcast(f"[{username}]: {text}", exclude=sock)
                send_msg(sock, f"[you]: {text}")
    except Exception as e:
        print(f"[!] Error with {addr}: {e}")
    finally:
        with lock:
            username = clients.pop(sock, str(addr))
        broadcast(f"[SERVER] <<< {username} has left the chat.")
        sock.close()
        print(f"[-] Disconnected: {addr} ({username})")


def main():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen()
    print(f"[SERVER] Listening on {HOST}:{PORT} …")
    while True:
        sock, addr = server.accept()
        t = threading.Thread(target=handle_client, args=(sock, addr), daemon=True)
        t.start()

if __name__ == "__main__":
    main()