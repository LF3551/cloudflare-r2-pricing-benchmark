// Name an S3 request and put it in R2's Class A, Class B or free list.
// The lists are the ones on https://developers.cloudflare.com/r2/pricing/ (read 2026-12-30).

export const CLASS = {
    // Class A
    ListBuckets: 'A',
    PutBucket: 'A',
    ListObjects: 'A',
    PutObject: 'A',
    CopyObject: 'A',
    CompleteMultipartUpload: 'A',
    CreateMultipartUpload: 'A',
    ListMultipartUploads: 'A',
    UploadPart: 'A',
    UploadPartCopy: 'A',
    ListParts: 'A',
    PutBucketEncryption: 'A',
    PutBucketCors: 'A',
    PutBucketLifecycleConfiguration: 'A',
    // Class B
    HeadBucket: 'B',
    HeadObject: 'B',
    GetObject: 'B',
    GetBucketEncryption: 'B',
    GetBucketLocation: 'B',
    GetBucketCors: 'B',
    GetBucketLifecycleConfiguration: 'B',
    // Free
    DeleteObject: 'free',
    DeleteBucket: 'free',
    AbortMultipartUpload: 'free',
};

export function operation(method, rawUrl, headers = {}) {
    const url = new URL(rawUrl, 'http://localhost');
    const q = url.searchParams;
    const [bucket, ...rest] = url.pathname.split('/').filter(Boolean);
    const key = rest.join('/');
    const copy = Boolean(headers['x-amz-copy-source']);

    if (!bucket) return 'ListBuckets';
    if (!key) {
        if (method === 'HEAD') return 'HeadBucket';
        if (method === 'PUT') {
            if (q.has('cors')) return 'PutBucketCors';
            if (q.has('encryption')) return 'PutBucketEncryption';
            if (q.has('lifecycle')) return 'PutBucketLifecycleConfiguration';
            return 'PutBucket';
        }
        if (method === 'DELETE') return 'DeleteBucket';
        if (method === 'POST' && q.has('delete')) return 'DeleteObjects';
        if (q.has('uploads')) return 'ListMultipartUploads';
        if (q.has('location')) return 'GetBucketLocation';
        if (q.has('cors')) return 'GetBucketCors';
        if (q.has('encryption')) return 'GetBucketEncryption';
        if (q.has('lifecycle')) return 'GetBucketLifecycleConfiguration';
        return 'ListObjects'; // ListObjects and ListObjectsV2
    }
    if (method === 'HEAD') return 'HeadObject';
    if (method === 'GET') return q.has('uploadId') ? 'ListParts' : 'GetObject';
    if (method === 'DELETE') return q.has('uploadId') ? 'AbortMultipartUpload' : 'DeleteObject';
    if (method === 'POST') return q.has('uploads') ? 'CreateMultipartUpload' : 'CompleteMultipartUpload';
    if (method === 'PUT') {
        if (q.has('partNumber')) return copy ? 'UploadPartCopy' : 'UploadPart';
        return copy ? 'CopyObject' : 'PutObject';
    }
    return `${method}?`;
}

export const classOf = (op) => CLASS[op] ?? 'not listed';
