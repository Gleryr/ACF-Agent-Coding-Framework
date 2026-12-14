"""只读 stdio 服务，启动时绑定一份本地设计。"""
from mcp.server.fastmcp import FastMCP

from .design import problems, read_design
from .render import render


def serve(path):
    doc = read_design(path)
    service = FastMCP("acf")

    @service.tool()
    def validate_design() -> list[str]:
        """返回结构、引用和待决问题。未核对源码及用户批准。"""
        return list(problems(doc))

    @service.tool()
    def render_design() -> str:
        """读取当前设计审阅稿。"""
        errors = list(problems(doc, allow_pending=True))
        if errors:
            raise ValueError("\n".join(errors))
        return render(doc)

    @service.tool()
    def get_function(function_id: str) -> dict:
        """按编号读取函数设计，含校验归属与步骤。"""
        for fn in doc["functions"]:
            if fn["id"] == function_id:
                return fn
        raise ValueError("指定的函数编号不存在")

    service.run(transport="stdio")
