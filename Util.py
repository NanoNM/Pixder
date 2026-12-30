import json
import os
import time
import threading
from ssl import SSLError
from urllib import parse

import requests


'''
工具包 存放一些公用组件
'''


class PixivRequestGate:
    """进程内共享的 Pixiv AJAX 限流闸门，所有分析线程共用。"""
    _condition = threading.Condition()
    _blocked_until = 0.0
    _consecutive_429 = 0
    _max_cooldown = 15 * 60

    @classmethod
    def wait(cls):
        with cls._condition:
            while True:
                remaining = cls._blocked_until - time.monotonic()
                if remaining <= 0:
                    return
                print(f"Pixiv 全局限流冷却中，剩余 {int(remaining) + 1} 秒")
                cls._condition.wait(timeout=remaining)

    @classmethod
    def rate_limited(cls, retry_after=None):
        with cls._condition:
            cls._consecutive_429 += 1
            fallback = min(
                60 * (2 ** min(cls._consecutive_429 - 1, 4)),
                cls._max_cooldown
            )
            try:
                delay = max(1, int(retry_after)) if retry_after else fallback
            except (TypeError, ValueError):
                delay = fallback
            delay = min(delay, cls._max_cooldown)
            cls._blocked_until = max(
                cls._blocked_until,
                time.monotonic() + delay
            )
            print(
                f"Pixiv 触发全局限流：暂停所有分析请求 {delay} 秒"
                f"（连续 429：{cls._consecutive_429}）"
            )
            cls._condition.notify_all()

    @classmethod
    def request_succeeded(cls):
        with cls._condition:
            cls._consecutive_429 = 0


class FileAnalysis:
    def fileAnalysis(self, date, init):
        i = 1
        for obj in date:
            i += 1
            # 避免风控加的延迟
            ids = obj['illustId']
            while True:
                # print('解析ID: '+id)
                jsonDate = self.work(obj['illustId'], init)
                if not isinstance(jsonDate, dict):
                    print('解析失败，等待后重试: ' + ids)
                    time.sleep(30)
                    continue
                if not jsonDate.get('error', True):
                    break
                print('解析错误，等待 30 秒后重试: ' + ids)
                time.sleep(30)
            obj['illustTitle'] = jsonDate['body']['illustTitle']
            obj['tags'] = jsonDate['body']['tags']['tags']
            obj['original'] = jsonDate['body']['urls']['original']
            obj['likeCon'] = jsonDate['body']['bookmarkCount']
            obj['pageCount'] = jsonDate['body']['pageCount']
            # print('解析完成: ' + id)

    # def panterAnalysis(self, date, init):
    #     i = 1
    #     for obj in date:
    #         i += 1
    #         jsonDate = self.work(obj['illustId'], init)
    #         obj['illustTitle'] = jsonDate['body']['illustTitle']
    #         obj['tags'] = jsonDate['body']['tags']['tags']
    #         obj['original'] = jsonDate['body']['urls']['original']
    #         obj['likeCon'] = jsonDate['body']['likeCount']

    # @staticmethod
    # def work(ID, init):
    #     # print("分析"+ID)
    #     ID = str(ID)
    #     url = init.signUrl.replace("PixId", ID)
    #     print("分析 URL: " + url)
    #     while True:
    #         try:
    #             # response = init.se.get(url, proxies=init.proxies, headers=init.headers, verify=False, ).text
    #             response = requests.request("GET", url, proxies=init.proxies).text
    #             # print(response)
    #             # html = init.se.get(url, proxies=init.proxies, headers=init.headers).text
    #             jsonDate = json.loads(response)
    #             # print("分析结束" + ID)
    #             return jsonDate
    #         except Exception as e:
    #             print('获取' + ID + '图片信息失败了错误原因: ')
    #             print('地址' + url + str(e), end='\n重试中\n')
    #             time.sleep(5)
    #             pass
    #         except requests.exceptions.SSLError as e:
    #             print('获取' + ID + '图片信息失败了错误原因: ')
    #             print('地址' + url + str(e), end='\n重试中\n')
    #             time.sleep(5)
    #             pass
    @staticmethod
    def work(ID, init):
        ID = str(ID)
        url = init.signUrl.replace("PixId", ID)

        print("分析 URL: " + url)

        max_retries = 3

        for attempt in range(max_retries):
            try:
                # 发起请求前先检查进程级冷却状态，避免线程各自重试形成请求风暴。
                PixivRequestGate.wait()
                response = requests.get(
                    url,
                    proxies=init.proxies,
                    headers=init.headers,
                    timeout=(10, 30)
                )

                if response.status_code == 429:
                    retry_after = response.headers.get("Retry-After")
                    print(f"Pixiv 限流，ID={ID}，Retry-After={retry_after}")
                    PixivRequestGate.rate_limited(retry_after)
                    return None

                response.raise_for_status()

                if "text/html" in response.headers.get("Content-Type", "").lower():
                    print(f"ID={ID} 返回 HTML，可能需要重新验证登录")
                    return None

                result = response.json()
                PixivRequestGate.request_succeeded()
                return result

            except requests.exceptions.SSLError as e:
                print(f"ID={ID} SSL 错误：{e}")

            except requests.exceptions.RequestException as e:
                print(f"ID={ID} 请求失败：{e}")

            except ValueError as e:
                print(f"ID={ID} JSON 解析失败：{e}")
                return None

            if attempt < max_retries - 1:
                time.sleep(5 * (attempt + 1))

        print(f"ID={ID} 请求最终失败")
        return None


    @staticmethod
    def UnfinishedTask(init, index, threadInfo, mode):
        unfinishedTaskInfo = {
            "name": init.name,
            "projectName": "log",
            "MaxPage": init.pagenum,
            "minlike": init.minlike,
            "thread": init.thread,
            "classify": init.classify,
            "nowPage": index,
            "mode": mode,

        }
        if os.path.exists(parse.unquote(init.folderName) + '' + os.sep + 'lastTask'):
            pass
        else:
            os.makedirs(parse.unquote(init.folderName) + '' + os.sep + 'lastTask')
        with open('.' + os.sep + parse.unquote(init.folderName) + os.sep + 'lastTask' + os.sep + 'main.log', 'w',
                  encoding='utf-8') as file:
            file.write(json.dumps(unfinishedTaskInfo, ensure_ascii=False))

        if os.path.exists(parse.unquote(init.folderName) + '' + os.sep + 'lastTask'):
            pass
        else:
            os.makedirs(parse.unquote(init.folderName) + '' + os.sep + 'lastTask')
        with open('.' + os.sep + parse.unquote(init.folderName) + os.sep + 'lastTask' + os.sep + str(threadInfo[
            'threadID']) + '.log', 'w',
                  encoding='utf-8') as file:
            file.write(json.dumps(threadInfo, ensure_ascii=False))

    @staticmethod
    def panterUnfinishedTask(init, index, threadInfo, mode):
        unfinishedTaskInfo = {
            "name": init.name,
            "projectName": "log",
            "MaxPage": init.pagenum,
            "minlike": init.minlike,
            "thread": 1,
            "classify": init.classify,
            "nowPage": index,
            "all": mode,

        }

        try:
            if os.path.exists(init.name + '' + os.sep + 'lastTask'):
                pass
            else:
                os.mkdir(init.name + '' + os.sep + 'lastTask')
        except OSError as error:
            print(error)
        if os.path.exists(init.name + '' + os.sep + 'lastTask'):
            pass
        else:
            os.makedirs(init.name + '' + os.sep + 'lastTask')
        with open('.' + os.sep + init.name + os.sep + 'lastTask' + os.sep + 'main.log', 'w', encoding='utf-8') as file:
            file.write(json.dumps(unfinishedTaskInfo, ensure_ascii=False))

        if os.path.exists(init.name + '' + os.sep + 'lastTask'):
            pass
        else:
            os.makedirs(init.name + '' + os.sep + 'lastTask')
        with open('.' + os.sep + init.name + os.sep + 'lastTask' + os.sep + 'main.log', 'w',
                  encoding='utf-8') as file:
            file.write(json.dumps(threadInfo, ensure_ascii=False))


class Judge:
    @staticmethod
    def checkLikeNum(num, date):
        if int(date) > int(num):
            return False
        else:
            return True
