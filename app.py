import os
import json
from datetime import datetime
from flask import Flask, request, abort
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import MessageEvent, TextMessage, TextSendMessage
import gspread
from google.oauth2.service_account import Credentials

app = Flask(__name__)

LINE_CHANNEL_SECRET = os.environ.get('LINE_CHANNEL_SECRET')
LINE_CHANNEL_ACCESS_TOKEN = os.environ.get('LINE_CHANNEL_ACCESS_TOKEN')

line_bot_api = LineBotApi(LINE_CHANNEL_ACCESS_TOKEN)
handler = WebhookHandler(LINE_CHANNEL_SECRET)

# ユーザーの入力状態を管理
user_states = {}

def get_sheet():
    scopes = ['https://www.googleapis.com/auth/spreadsheets']
    creds_json = os.environ.get('GOOGLE_CREDENTIALS')
    creds_dict = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    client = gspread.authorize(creds)
    sheet_id = os.environ.get('GOOGLE_SHEET_ID')
    sheet = client.open_by_key(sheet_id).sheet1
    return sheet

def save_to_sheet(date, tasks, problems):
    sheet = get_sheet()
    # ヘッダーがなければ追加
    if sheet.row_count == 0 or sheet.cell(1, 1).value != '日付':
        sheet.insert_row(['日付', '今日やること', '問題点'], 1)
    sheet.append_row([date, tasks, problems])

@app.route('/webhook', methods=['POST'])
def webhook():
    signature = request.headers['X-Line-Signature']
    body = request.get_data(as_text=True)
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        abort(400)
    return 'OK'

@handler.add(MessageEvent, message=TextMessage)
def handle_message(event):
    user_id = event.source.user_id
    text = event.message.text.strip()

    if user_id not in user_states:
        user_states[user_id] = {'step': None}

    state = user_states[user_id]

    if state['step'] is None:
        # 朝の質問への返答開始
        state['step'] = 'tasks'
        reply = '今日やることを教えてください。'

    elif state['step'] == 'tasks':
        state['tasks'] = text
        state['step'] = 'problems'
        reply = '問題点はありますか？（なければ「なし」と入力）'

    elif state['step'] == 'problems':
        date = datetime.now().strftime('%Y-%m-%d')
        try:
            save_to_sheet(date, state['tasks'], text)
            reply = f'✅ 記録しました！\n📅 {date}\n📝 {state["tasks"]}\n⚠️ {text}'
        except Exception as e:
            reply = f'保存エラー: {str(e)}'
        user_states[user_id] = {'step': None}

    line_bot_api.reply_message(event.reply_token, TextSendMessage(text=reply))

@app.route('/morning', methods=['GET', 'POST'])
def morning():
    """cron-job.orgから毎朝叩かれるエンドポイント"""
    user_id = os.environ.get('LINE_USER_ID')
    if not user_id:
        return 'USER_ID not set', 500

    today = datetime.now().strftime('%Y年%m月%d日')
    message = f'おはようございます！🌅\n{today}の日報を入力してください。\n\n最初に「今日やること」を送ってください。'

    # ユーザーの状態をリセット
    user_states[user_id] = {'step': 'tasks'}

    line_bot_api.push_message(user_id, TextSendMessage(text=message))
    return 'OK'

@app.route('/')
def index():
    return 'Daily Report Bot is running!'

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
