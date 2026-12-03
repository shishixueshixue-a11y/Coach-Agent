"""给一个手机号发一条真实验证码短信，用来验证阿里云配置是否填对。

用法（在 backend 目录）：
    python -m scripts.send_test_sms 13800138000
    python -m scripts.send_test_sms 13800138000 --code 123456   # 顺便核验

它直接走 `.env` 里的 SMS_PROVIDER：
- pnvs：真发（扣一条套餐），成功后打印 RequestId / OutId；
- mock：不联网，打印验证码 123456 并本地核验。

配置错时会把阿里云的原始错误码打出来，比在控制台翻日志快。
"""

from __future__ import annotations

import argparse
import sys

from app.config import get_settings
from app.providers.sms import get_sms_provider
from app.providers.sms.base import SmsError


def main() -> int:
    parser = argparse.ArgumentParser(description="发送一条测试验证码短信")
    parser.add_argument("phone", help="11 位手机号，例如 13800138000")
    parser.add_argument("--code", default="", help="可选：把收到的验证码传进来做核验")
    args = parser.parse_args()

    settings = get_settings()
    print(f"SMS_PROVIDER = {settings.sms_provider}")
    print(
        f"签名 = {settings.sms_sign_name or '(空)'}  模板 = {settings.sms_template_code or '(空)'}"
    )

    provider = get_sms_provider()
    if not hasattr(provider, "send_verify_code"):
        print("当前 Provider 不支持验证码发送")
        return 1

    try:
        result = provider.send_verify_code(args.phone)
    except SmsError as exc:
        print(f"\n发送失败：{exc.message}")
        print("可重试：" + ("是" if exc.retryable else "否（配置或号码问题，改完再试）"))
        return 1

    print(f"\n已提交：RequestId={result.message_id} OutId={result.out_id}")
    if result.debug_code:
        print(f"平台回传的验证码（调试模式）：{result.debug_code}")
    print("看手机是否收到 6 位验证码。")

    if args.code:
        try:
            passed = provider.check_verify_code(args.phone, args.code, result.out_id)
        except SmsError as exc:
            print(f"核验失败：{exc.message}")
            return 1
        print("核验结果：" + ("通过 ✅" if passed else "不通过 ❌（码错或已过期）"))
        return 0 if passed else 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
