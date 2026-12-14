# Dependency inventory

ACF uses independently installed tools. No third-party library, compiler, model weights or SDK binaries are bundled in this source tree.

| Component | Role | License in tested distribution |
|---|---|---|
| [jsonschema](https://github.com/python-jsonschema/jsonschema) 4.26.0 | Contract validation | MIT |
| [mcp](https://github.com/modelcontextprotocol/python-sdk) 1.30.0 | Optional read-only stdio service | MIT |

The build backend is setuptools. C++ editing uses an external Clang installation. The demonstration uses an external compiler, CMake, CTest and Ninja. Git is used for Git workspaces. CI uses checkout and setup-python actions. Check the licenses of installed versions and transitive dependencies separately before redistributing any binary environment.

This inventory covers direct Python dependencies in the tested environment. It does not grant a license to the project itself.
