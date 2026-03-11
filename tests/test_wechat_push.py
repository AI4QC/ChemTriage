import sys
import logging
from chemconsensus.iot.notifier import WeChatNotifier

logging.basicConfig(level=logging.INFO)

import pytest

@pytest.mark.skip(reason="Interactive test requires user input")
def test_push():
    print("=== ChemConsensus 微信推送测试工具 ===")
    print("1. 测试 Webhook (ServerChan/企业微信群机器人)")
    print("2. 测试 企业微信自建应用 (Wecomchan 方式 - 免费)")
    print("3. 测试 PushPlus (个人免费方案 - 推荐)")
    
    choice = input("\n请选择测试类型 (1/2/3): ")
    
    if choice == "1":
        webhook = input("请输入 Webhook URL 或 ServerChan SendKey: ")
        if not webhook.startswith("http"):
            url = f"https://sctapi.ftqq.com/{webhook}.send"
        else:
            url = webhook
        notifier = WeChatNotifier(webhook_url=url)
    elif choice == "2":
        corpid = input("请输入 企业ID (corpid): ")
        corpsecret = input("请输入 应用Secret (corpsecret): ")
        agentid = input("请输入 应用AgentID (agentid): ")
        notifier = WeChatNotifier(corpid=corpid, corpsecret=corpsecret, agentid=agentid)
    elif choice == "3":
        token = input("请输入您的 PushPlus Token: ")
        notifier = WeChatNotifier(pushplus_token=token)
    else:
        print("无效选择。")
        return

    mock_report = """# 🚨 ChemConsensus 警报测试
    
这是一个来自 PushPlus 的测试消息。如果您的手机收到了这条消息，说明您的个人微信推送通道已经畅通！
- **Risk Level**: CRITICAL
- **Reasoning**: Individual push channel successfully established.
"""
    
    print("\n正在尝试发送...")
    success = notifier.dispatch_alert(mock_report)
    
    if success:
        print("\n✅ 发送成功！请检查您的微信。")
    else:
        print("\n❌ 发送失败。请检查 Token 是否正确，或者网络是否受限。")

if __name__ == "__main__":
    test_push()
