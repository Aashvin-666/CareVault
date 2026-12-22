def include_object(obj, name, type_, reflected, compare_to):
    return not (type_ == "table" and "_fts" in name.lower())
