/* Keys kept by name in the software key store: "make" creates them, "use" (another process, another wineserver) uses and deletes them. */
#include <windows.h>
#include <bcrypt.h>
#include <ncrypt.h>
#include <stdio.h>
#include <string.h>
#ifndef BCRYPT_ECDH_P256_ALGORITHM
#define BCRYPT_ECDH_P256_ALGORITHM L"ECDH_P256"
#endif
static int failures;
#define check(ok, ...) do { if (!(ok)) { failures++; printf("FAIL %d: ", __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)
#define SIGN L"Transom check Sign", 0, 0
#define RSAK L"transom check rsa", 0, 0

static void agree(NCRYPT_PROV_HANDLE prov, NCRYPT_KEY_HANDLE a)
{
    BYTE pub[256], out[2][32];
    DWORD size, i, len;
    NCRYPT_KEY_HANDLE b, pa = 0, pb = 0;
    NCRYPT_SECRET_HANDLE s;
    WCHAR hash[] = L"SHA256";
    NCryptBuffer buf = { sizeof(hash), KDF_HASH_ALGORITHM, hash };
    NCryptBufferDesc desc = { 0, 1, &buf };
    LONG r;

    r = NCryptCreatePersistedKey(prov, &b, BCRYPT_ECDH_P256_ALGORITHM, NULL, 0, 0); check(!r, "create %lx", r);
    if (r) return;
    r = NCryptFinalizeKey(b, 0); check(!r, "finalize %lx", r);
    r = NCryptExportKey(a, 0, BCRYPT_ECCPUBLIC_BLOB, NULL, pub, sizeof(pub), &size, 0); check(!r, "export %lx", r);
    r = NCryptImportKey(prov, 0, BCRYPT_ECCPUBLIC_BLOB, NULL, &pa, pub, size, 0); check(!r, "import %lx", r);
    r = NCryptExportKey(b, 0, BCRYPT_ECCPUBLIC_BLOB, NULL, pub, sizeof(pub), &size, 0); check(!r, "export %lx", r);
    r = NCryptImportKey(prov, 0, BCRYPT_ECCPUBLIC_BLOB, NULL, &pb, pub, size, 0); check(!r, "import %lx", r);
    for (i = 0; i < 2; i++)
    {
        r = NCryptSecretAgreement(i ? b : a, i ? pa : pb, &s, 0); check(!r, "agreement %lx", r);
        if (r) return;
        r = NCryptDeriveKey(s, BCRYPT_KDF_HASH, &desc, out[i], 32, &len, 0); check(!r && len == 32, "derive %lx", r);
        NCryptFreeObject(s);
    }
    check(!memcmp(out[0], out[1], 32), "the two sides disagree");
    NCryptFreeObject(pa); NCryptFreeObject(pb); NCryptFreeObject(b);
}

int main(int argc, char **argv)
{
    NCRYPT_PROV_HANDLE prov, tpm;
    NCRYPT_KEY_HANDLE key, rsa, ecdh, other;
    BYTE hash[32] = {1, 2, 3}, sig[512], blob[2048];
    DWORD size, value, seen = 0;
    NCryptKeyName *name; void *state = NULL;
    WCHAR text[100];
    LONG r;

    setvbuf(stdout, NULL, _IONBF, 0);
    r = NCryptOpenStorageProvider(&prov, L"Microsoft Software Key Storage Provider", 0); check(!r, "provider %lx", r);
    r = NCryptOpenStorageProvider(&tpm, L"Microsoft Platform Crypto Provider", 0); check(r, "there is no TPM");
    if (argc > 1 && !strcmp(argv[1], "make"))
    {
        r = NCryptOpenKey(prov, &key, SIGN); check(r == (LONG)0x80090016, "missing key gives %lx", r);
        r = NCryptCreatePersistedKey(prov, &key, L"ECDSA_P256", SIGN); check(!r, "create %lx", r);
        r = NCryptOpenKey(prov, &other, SIGN); check(r == (LONG)0x80090016, "key exists before it is finalized: %lx", r);
        r = NCryptFinalizeKey(key, 0); check(!r, "finalize %lx", r);
        r = NCryptCreatePersistedKey(prov, &other, L"ECDSA_P256", SIGN); check(r == (LONG)0x8009000f, "second create gives %lx", r);
        r = NCryptCreatePersistedKey(prov, &other, L"ECDSA_P256", L"Transom check Sign", 0, 0x80); check(!r, "overwrite %lx", r);
        r = NCryptFinalizeKey(other, 0); check(!r, "finalize overwrite %lx", r);
        r = NCryptCreatePersistedKey(prov, &rsa, L"RSA", RSAK); check(!r, "create rsa %lx", r);
        value = 2048;
        r = NCryptSetProperty(rsa, NCRYPT_LENGTH_PROPERTY, (BYTE *)&value, 4, 0); check(!r, "length %lx", r);
        value = 2; /* NCRYPT_ALLOW_PLAINTEXT_EXPORT_FLAG */
        r = NCryptSetProperty(rsa, L"Export Policy", (BYTE *)&value, 4, 0); check(!r, "policy %lx", r);
        r = NCryptFinalizeKey(rsa, 0); check(!r, "finalize rsa %lx", r);
        r = NCryptCreatePersistedKey(prov, &ecdh, BCRYPT_ECDH_P256_ALGORITHM, L"transom check ecdh", 0, 0); check(!r, "create ecdh %lx", r);
        r = NCryptFinalizeKey(ecdh, 0); check(!r, "finalize ecdh %lx", r);
        /* signed now, verified by the next run: it is the same key */
        r = NCryptSignHash(other, NULL, hash, 32, sig, sizeof(sig), &size, 0); check(!r && size == 64, "sign %lx %lu", r, size);
        RegSetKeyValueW(HKEY_CURRENT_USER, L"Software\\transom-check", L"sig", REG_BINARY, sig, 64);
    }
    else
    {
        size = 64;
        RegGetValueW(HKEY_CURRENT_USER, L"Software\\transom-check", L"sig", RRF_RT_REG_BINARY, NULL, sig, &size);
        r = NCryptOpenKey(prov, &key, L"TRANSOM CHECK sign", 0, 0); check(!r, "open %lx", r);
        if (r) return 1;
        r = NCryptVerifySignature(key, NULL, hash, 32, sig, 64, 0); check(!r, "verify %lx", r);
        hash[0]++; r = NCryptVerifySignature(key, NULL, hash, 32, sig, 64, 0); check(r, "wrong hash verifies");
        r = NCryptExportKey(key, 0, BCRYPT_ECCPRIVATE_BLOB, NULL, blob, sizeof(blob), &size, 0); check(r, "private key exported");
        r = NCryptExportKey(key, 0, BCRYPT_ECCPUBLIC_BLOB, NULL, blob, sizeof(blob), &size, 0); check(!r, "public export %lx", r);
        r = NCryptGetProperty(key, L"Name", (BYTE *)text, sizeof(text), &size, 0); check(!r, "name %lx", r);
        r = NCryptOpenKey(prov, &rsa, RSAK); check(!r, "open rsa %lx", r);
        r = NCryptGetProperty(rsa, L"Length", (BYTE *)&value, 4, &size, 0); check(!r && value == 2048, "length %lx %lu", r, value);
        r = NCryptExportKey(rsa, 0, BCRYPT_RSAFULLPRIVATE_BLOB, NULL, blob, sizeof(blob), &size, 0); check(!r, "allowed export %lx", r);
        r = NCryptOpenKey(prov, &ecdh, L"transom check ecdh", 0, 0); check(!r, "open ecdh %lx", r);
        agree(prov, ecdh);
        while (!(r = NCryptEnumKeys(prov, NULL, &name, &state, 0)))
        {
            if (!wcsncmp(name->pszName, L"Transom", 7) || !wcsncmp(name->pszName, L"transom", 7)) seen++;
            NCryptFreeBuffer(name);
        }
        NCryptFreeBuffer(state);
        check(r == (LONG)0x8009002a && seen == 3, "enumeration %lx, %lu keys", r, seen);
        r = NCryptDeleteKey(key, 0); check(!r, "delete %lx", r);
        r = NCryptDeleteKey(rsa, 0); check(!r, "delete %lx", r);
        r = NCryptDeleteKey(ecdh, 0); check(!r, "delete %lx", r);
        r = NCryptOpenKey(prov, &key, SIGN); check(r == (LONG)0x80090016, "deleted key gives %lx", r);
    }
    printf("ncryptkeys %s: %d failures\n", argc > 1 ? argv[1] : "use", failures);
    return failures;
}
