import socket
import threading
import os
import sys

os.isfile = os.path.isfile

SERVER_IP   = "127.0.0.1"
SERVER_PORT = 5555
DOWNLOAD_DIR = "downloads"

os.makedirs(DOWNLOAD_DIR, exist_ok=True)

waiting_download = threading.Event()
download_size    = [0]

def receive_loop(sock):
    buffer = b""
    in_download = False
    remaining   = 0
    filename    = [""]
    while True:
        try:
            chunk = sock.recv(4096)
            if not chunk:
                print("\n[CLIENT] Disconnected from server.")
                os.kill(os.getpid(), 9)
                break
            
            buffer += chunk
            
            while len(buffer) > 0:
                if in_download:
                    if len(buffer) >= remaining:
                        path = os.path.join(DOWNLOAD_DIR, filename[0])
                        with open(path, "wb") as f:
                            f.write(buffer[:remaining])
                        print(f"\n[FILE]  File saved to '{path}'")
                        buffer = buffer[remaining:]
                        in_download = False
                        remaining = 0
                    else:
                        break
                else:
                    newline = buffer.find(b"\n")
                    if newline == -1:
                        break
                    
                    line = buffer[:newline]
                    buffer = buffer[newline+1:]
                    text = line.decode(errors="replace").strip()
                    
                    if not text:
                        continue
                        
                    if "[FILE] Sending" in text and "bytes" in text:
                        print(text)
                        while len(buffer) < 8:
                            more = sock.recv(8 - len(buffer))
                            if not more:
                                break
                            buffer += more
                        
                        file_size = int.from_bytes(buffer[:8], "big")
                        download_size[0] = file_size
                        buffer = buffer[8:]
                        
                        import re
                        m = re.search(r"'(.+?)'", text)
                        filename[0] = m.group(1) if m else "downloaded_file"
                        
                        remaining = file_size
                        in_download = True
                    else:
                        print(text)
        except Exception as e:
            print(f"\n[CLIENT] Receive error: {e}")
            break

def upload_file(sock):
    
    path = input("[UPLOAD] Enter the local file path: ").strip().replace('"', '')
    if not os.path.isfile(path):
        print("[UPLOAD] File not found.")
        return

    size = os.path.getsize(path)
    if size > 150 * 1024:
        print(f"[UPLOAD] File too large ({size} bytes). Max is 150 KB.")
        return
    
    filename = os.path.basename(path)

    
    sock.sendall(b"/upload\n")
    import time; time.sleep(0.3)
    
    sock.sendall((filename + "\n").encode())
    import time; time.sleep(0.1)
    
    sock.sendall((str(size) + "\n").encode())
    import time; time.sleep(0.2)

    with open(path, "rb") as f:
        sock.sendall(f.read())
    print(f"[UPLOAD] Sent '{filename}' ({size} bytes).")

def main():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((SERVER_IP, SERVER_PORT))
    except Exception as e:
        print(f"[CLIENT] Cannot connect: {e}")
        sys.exit(1)
    print(f"[CLIENT] Connected to {SERVER_IP}:{SERVER_PORT}")
    t = threading.Thread(target=receive_loop, args=(sock,), daemon=True)
    t.start()
    print("[CLIENT] Commands: /help /users  /rps  /startgame /upload  /download  /time  /quit")
    print("[CLIENT] Or just type a message to chat.\n")
    while True:
        try:
            text = input()
        except (EOFError, KeyboardInterrupt):
            sock.sendall(b"/quit\n")
            break
        if not text.strip():
            continue
        if text.strip().lower().startswith("/upload"):
            upload_file(sock)
        else:
            sock.sendall((text + "\n").encode())
        if text.strip() == "/quit":
            break
    sock.close()
    print("[CLIENT] Goodbye.")

if __name__ == "__main__":
    main()