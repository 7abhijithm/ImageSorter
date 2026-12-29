import hashlib, shutil

def copy_verified(source,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    before=source.stat()
    with dest.open('xb') as out:
        try:
            with source.open('rb') as inp:shutil.copyfileobj(inp,out)
            out.flush();out.close()
            with source.open('rb') as a,dest.open('rb') as b:
                if hashlib.file_digest(a,'sha256').digest()!=hashlib.file_digest(b,'sha256').digest():raise IOError('Copy verification failed')
            after=source.stat()
            if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise IOError('Source changed')
            shutil.copystat(source,dest)
        except BaseException:
            out.close();dest.unlink(missing_ok=True);raise
