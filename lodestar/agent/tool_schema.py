"""Validate the JSON-schema subset used by host tools, including nested state."""
import math

def schema_error(value,rule,path='arguments',depth=0):
    if depth>16:return path+' exceeds schema nesting limit'
    kind=rule.get('type')
    types={'string':str,'integer':int,'boolean':bool,'array':list,'object':dict,'null':type(None)}
    if kind=='number':
        valid=type(value) in (int,float) and math.isfinite(value)
    else:
        valid=kind is None or (kind in types and type(value) is types[kind])
    if not valid:return path+' has invalid type'
    if 'enum' in rule and value not in rule['enum']:return path+' is outside allowed values'
    if isinstance(value,dict):
        props=rule.get('properties',{})
        if any(k not in value for k in rule.get('required',[])):return path+' is missing required fields'
        if rule.get('additionalProperties') is False and set(value)-set(props):return path+' has unknown fields'
        for key,part in value.items():
            if key in props:
                error=schema_error(part,props[key],path+'.'+key,depth+1)
                if error:return error
    elif isinstance(value,list):
        if len(value)<rule.get('minItems',0) or len(value)>rule.get('maxItems',len(value)):return path+' outside allowed size'
        for i,part in enumerate(value):
            error=schema_error(part,rule.get('items',{}),path+'['+str(i)+']',depth+1)
            if error:return error
    elif isinstance(value,str):
        if len(value)<rule.get('minLength',0) or len(value)>rule.get('maxLength',len(value)):
            lower=rule.get('minLength',0)
            upper=rule.get('maxLength')
            allowed=f'{lower}..{upper}' if upper is not None else f'at least {lower}'
            correction='Shorten' if len(value)>=lower else 'Expand'
            return f'{path} outside allowed length: received {len(value)} characters; allowed {allowed} characters. {correction} the value before retrying.'
    elif type(value) in (int,float):
        if value<rule.get('minimum',value) or value>rule.get('maximum',value):return path+' outside allowed range'
    return None
