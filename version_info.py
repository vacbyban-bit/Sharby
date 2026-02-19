"""Generate Windows version info for PyInstaller."""

VSVersionInfo = f"""
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0),
    prodvers=(1, 0, 0, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          u'040904B0',
          [
            StringStruct(u'CompanyName', u'Sharby'),
            StringStruct(u'FileDescription', u'Sharby - Mouse & Keyboard Sharing'),
            StringStruct(u'FileVersion', u'1.0.0.0'),
            StringStruct(u'InternalName', u'Sharby'),
            StringStruct(u'LegalCopyright', u'Copyright 2026'),
            StringStruct(u'OriginalFilename', u'Sharby.exe'),
            StringStruct(u'ProductName', u'Sharby'),
            StringStruct(u'ProductVersion', u'1.0.0.0'),
          ]
        )
      ]
    ),
    VarFileInfo([VarStruct(u'Translation', [1033, 1200])])
  ]
)
"""

if __name__ == "__main__":
    with open("file_version_info.txt", "w") as f:
        f.write(VSVersionInfo.strip())
    print("file_version_info.txt written")
