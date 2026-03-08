import sys
import logging
from chemconsensus.iot.notifier import WeChatNotifier

logging.basicConfig(level=logging.INFO)

def test_push(sendkey: str):
    # The URL pattern for ServerChan SendKey is https://sctapi.ftqq.com/[SENDKEY].send
    # If the user provides just the token, we build the URL for them.
    if not sendkey.startswith("http"):
        url = f"https://sctapi.ftqq.com/{sendkey}.send"
    else:
        url = sendkey
        
    notifier = WeChatNotifier(webhook_url=url)
    
    mock_report = """# 🚨 ChemConsensus 警报测试
    
这是一个测试消息。如果您的手机收到了这条消息，说明您的微信推送通道已经畅通！
- **Risk Level**: CRITICAL
- **Reasoning**: Hardware communication link successfully established.
"""
    
    print(f"尝试发送至: {url}")
    success = notifier.dispatch_alert(mock_report)
    
    if success:
        print("\n✅ 发送成功！请检查您的微信。")
    else:
        print("\n❌ 发送失败。请检查 SendKey 是否拼写错误，或者您的机器网络是否受限。")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: uv run python test_wechat_push.py <YOUR_SERVERCHAN_SENDKEY_OR_URL>")
        sys.exit(1)
        
    test_push(sys.argv[1])
