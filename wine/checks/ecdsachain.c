/* A server certificate chain built from ECDSA certificates (leaf and intermediate P-256, root P-384, as Google Trust
 * Services issue them) must verify like an RSA one. Arguments: the server's certificates, leaf first, as DER files.
 * The chain is checked at a fixed time inside the leaf's validity, so the check does not expire with the certificate. */
#include <windows.h>
#include <wincrypt.h>
#include <stdio.h>

static PCCERT_CONTEXT load(HCERTSTORE store, const char *path)
{
    static BYTE buf[16384]; DWORD n = 0; PCCERT_CONTEXT cert = NULL;
    HANDLE f = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (f == INVALID_HANDLE_VALUE || !ReadFile(f, buf, sizeof(buf), &n, NULL)) { printf("FAIL cannot read %s\n", path); exit(1); }
    CloseHandle(f);
    if (!CertAddEncodedCertificateToStore(store, X509_ASN_ENCODING, buf, n, CERT_STORE_ADD_ALWAYS, &cert))
    { printf("FAIL %s is not a certificate (%#lx)\n", path, GetLastError()); exit(1); }
    return cert;
}

int main(int argc, char **argv)
{
    HCERTSTORE extra = CertOpenStore(CERT_STORE_PROV_MEMORY, 0, 0, 0, NULL);
    CERT_CHAIN_PARA para = {sizeof(para)}; PCCERT_CHAIN_CONTEXT chain; PCCERT_CONTEXT leaf = NULL;
    SSL_EXTRA_CERT_CHAIN_POLICY_PARA ssl = {{sizeof(ssl)}, AUTHTYPE_SERVER, 0, (WCHAR *)L"www.marticliment.com"};
    CERT_CHAIN_POLICY_PARA policy = {sizeof(policy), 0, &ssl}; CERT_CHAIN_POLICY_STATUS status = {sizeof(status)};
    SYSTEMTIME st = {2026, 11, 0, 15, 12}; FILETIME when; DWORD i, j; int bad = 0;
    for (i = 1; i < (DWORD)argc; i++) { PCCERT_CONTEXT c = load(extra, argv[i]); if (!leaf) leaf = c; }
    SystemTimeToFileTime(&st, &when);
    if (!CertGetCertificateChain(NULL, leaf, &when, extra, &para, 0, NULL, &chain)) { printf("FAIL CertGetCertificateChain %#lx\n", GetLastError()); return 1; }
    for (i = 0; i < chain->cChain; i++)
        for (j = 0; j < chain->rgpChain[i]->cElement; j++)
        {
            PCERT_CHAIN_ELEMENT e = chain->rgpChain[i]->rgpElement[j]; char name[256];
            CertGetNameStringA(e->pCertContext, CERT_NAME_SIMPLE_DISPLAY_TYPE, 0, NULL, name, sizeof(name));
            printf("element %lu: %s errors %#lx\n", j, name, e->TrustStatus.dwErrorStatus);
        }
    if (chain->TrustStatus.dwErrorStatus) { bad++; printf("FAIL chain errors %#lx\n", chain->TrustStatus.dwErrorStatus); }
    if (!CertVerifyCertificateChainPolicy(CERT_CHAIN_POLICY_SSL, chain, &policy, &status) || status.dwError)
    { bad++; printf("FAIL SSL policy error %#lx\n", status.dwError); }
    printf("done, %d bad\n", bad); return bad;
}
