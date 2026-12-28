import re

K1,B=1.4,0.75
MODEL=re.compile(r'\b[A-Z]{2,}[-_]\d+\b',re.ASCII|re.I)
ALIASES={'怪声':'异响','声音异常':'异响','发抖':'振动','抖动':'振动','震动':'振动',
         '出水压力':'出口压力','变低':'下降','出水量':'流量','减少':'下降','滴水':'渗漏','漏水':'渗漏',
         '风管':'风道','跑风':'漏风','送风':'风量','变小':'下降','忽快忽慢':'转速不稳',
         '起动不了':'启动失败','升温':'温升','开机':'启动','起动':'启动','轴封':'密封'}


def normalize(s):
    for src,dst in ALIASES.items():
        s=s.replace(src,dst)
    return s.upper()


def terms(s):
    result=[]
    for word in re.findall(r'[A-Z]+[-_]\d+|\d+(?:\.\d+)?|[A-Z]+|[\u4e00-\u9fff]+',s.upper()):
        if word.isascii():
            result.append(word)
        else:
            result.extend(word[i:i+2] for i in range(len(word)-1))
    return result
