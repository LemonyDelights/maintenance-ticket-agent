def stable(obj):
    if isinstance(obj,dict):
        return {k:stable(v) for k,v in obj.items() if k not in ('session_id','elapsed_ms','ms')}
    if isinstance(obj,list):
        return [stable(v) for v in obj]
    return obj
