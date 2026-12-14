_fs = None


def bind(fs):
    global _fs
    _fs = fs


def open(path, mode="r"):
    return _fs.open(path, mode)


def read(path):
    return _fs.read(path)


def write(path, data):
    _fs.write(path, data)


def listdir(path="."):
    return _fs.listdir(path)


def stat(path):
    return _fs.stat(path)
