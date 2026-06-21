
import requests
import json
import time

BASE_URL = "http://127.0.0.1:8080"

def test_chat(message):
    print(f"\n--- Testing: '{message}' ---")
    try:
        start_time = time.time()
        response = requests.post(f"{BASE_URL}/chat", json={"message": message}, timeout=120)
        end_time = time.time()
        
        if response.status_code == 200:
            data = response.json()
            print(f"Status: {response.status_code}")
            print(f"Time: {end_time - start_time:.2f}s")
            print(f"Response: {data.get('response')}")
            print(f"Audio URL: {data.get('audio_url')}")
            print(f"State: {data.get('state')}")
            return data
        else:
            print(f"Error: {response.status_code} - {response.text}")
            return None
    except Exception as e:
        print(f"Exception: {e}")
        return None

def test_memory():
    # 1. Teach a fact
    test_chat("My favorite color is neon green.")
    
    # 2. Recall the fact
    test_chat("What is my favorite color?")

def test_file_writing():
    test_chat("Write a poem about robots to a file named robot_poem.txt")

def test_lazy_tts(audio_url):
    if not audio_url:
        print("No audio URL to test.")
        return

    print(f"\n--- Testing Audio Fetch: {audio_url} ---")
    try:
        start = time.time()
        # The URL is relative, prepend base
        full_url = f"{BASE_URL}{audio_url}"
        res = requests.get(full_url)
        print(f"Audio Fetch Time: {time.time() - start:.2f}s")
        if res.status_code == 200:
            print(f"Audio Content Length: {len(res.content)} bytes")
        else:
            print(f"Audio Error: {res.status_code}")
    except Exception as e:
        print(f"Audio Exception: {e}")

if __name__ == "__main__":
    print(f"Testing Agent at {BASE_URL}")
    
    # 1. Simple Chat
    data = test_chat("Hello BMO!")
    if data:
        test_lazy_tts(data.get("audio_url"))
        
    # 2. Memory Test
    # test_memory()
    
    # 3. File Test
    # test_file_writing()
