Small programs that were used to find and check single faults in Wine, in the state they were left in. They are not a test suite:
some need files or helpers that are not here. Build one with `x86_64-w64-mingw32-gcc` and run it in a throwaway Wine prefix.
Each file says at its top what it checks. A program that prints nothing or `OK` and ends with 0 found no fault.
