# HTTP API

运行后由 [OpenAPI UI](http://localhost:8000/docs) 提供字段、请求示例和接口测试。API 前缀为 /api。JWT 请求添加 Authorization Bearer 和 X-Project-ID。API Key 绑定项目和权限。写入事件使用 POST /api/events，重复事件要求有效负载一致。Trace 列表使用 offset、limit、status、tool、start、end 参数。/api/stream 使用 SSE 输出记录。
