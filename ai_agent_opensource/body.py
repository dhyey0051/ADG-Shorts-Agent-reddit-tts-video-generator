import requests
import google.generativeai as genai

# 1. Connect to Gemini (Still need this!)
# Get your key at: https://aistudio.google.com/app/apikey
genai.configure(api_key="AIzaSyDU1c0F0lk96LxvAjta2AaJZ0WjYIqAXzE")
model = genai.GenerativeModel('gemini-2.5-flash')

def get_and_summarize_story():
    print("Opening Reddit's secret door...")
    
    # We go directly to the 'AmItheAsshole' JSON page
    url = "https://www.reddit.com/r/AmItheAsshole/top.json?limit=1&t=day"
    
    # We tell Reddit we are a regular browser
    headers = {'User-agent': 'Python/Script:v1.0 (Learning Project)'}
    
    response = requests.get(url, headers=headers)
    data = response.json()

    # Grab the story text
    raw_story = data['data']['children'][0]['data']['selftext']
    title = data['data']['children'][0]['data']['title']
    
    print(f"Found story: {title}")

    # 2. Tell Gemini to fix the story
    prompt = f"Rewrite this Reddit story to be a viral video script. Keep it under 150 words. Start with a hook. Story: {raw_story}"
    
    print("Gemini is rewriting...")
    ai_response = model.generate_content(prompt)
    clean_story = ai_response.text

    # 3. Save it for your friend's 'Body' code
    with open("script.txt", "w") as f:
        f.write(clean_story)
    
    print("Success! 'script.txt' is ready without any Reddit API keys.")

if __name__ == "__main__":
    get_and_summarize_story()