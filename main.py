import re
from datetime import datetime, timezone
from typing import Any, Optional
from fastapi import FastAPI, HTTPException, Path, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Team Task Manager API")

tasks_db = [
    {
        "id": 1,
        "title": "Thiet ke co so du lieu Shop AI",
        "description": "Xay dung cac luu tru bang va stored procedure toi uu hoa index",
        "assignee": "QuyDev",
        "priority": 1,
        "status": "todo",
        "created_at": "2026-07-01T09:50:00Z",
        "internal_notes": "Ghi chú bảo mật hệ thống: Chỉ quản trị viên được xem"
    }
]
class TaskCreateSchema(BaseModel):
    title: str = Field(..., min_length=3, max_length=150)
    description: str
    assignee: str = Field(..., min_length=2)
    priority: int = Field(..., ge=1, le=5)

class TaskUpdateSchema(BaseModel):
    title: str = Field(..., min_length=3, max_length=150)
    description: str
    assignee: str = Field(..., min_length=2)
    priority: int = Field(..., ge=1, le=5)
    status: str

class TaskPublicResponse(BaseModel):
    id: int
    title: str
    description: str
    assignee: str
    priority: int
    status: str
    created_at: str

def send_envelope(status_code: int, message: str, path: str, data: Any = None, error: Any = None) -> JSONResponse:
    # Lọc bảo mật: Nếu dữ liệu là danh sách hoặc object đơn lẻ, bọc qua Schema để giấu internal_notes
    filtered_data = None
    if data is not None:
        if isinstance(data, list):
            filtered_data = [TaskPublicResponse(**item).model_dump() for item in data]
        else:
            filtered_data = TaskPublicResponse(**data).model_dump()

    envelope = {
        "statusCode": status_code,
        "message": message,
        "data": filtered_data,
        "error": error,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "path": path
    }
    return JSONResponse(status_code=status_code, content=envelope)

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    error_msg = "Lỗi: Dữ liệu đầu vào sai định dạng hoặc thiếu trường bắt buộc!"
    error_code = "ERR-VAL-422: Gateway validation error: Input json parameters datatype hints mismatch or core required fields missing."
    
    for err in exc.errors():
        if "priority" in err.get("loc", []):
            error_msg = "Lỗi: Mức độ ưu tiên công việc không hợp lệ (Phải từ 1 đến 5)!"
            error_code = "ERR-TASK-02: Validation error: Priority field numerical bounds limits constraint violation. Value must be ge=1 and le=5."
            break

    return send_envelope(status_code=422, message=error_msg, path=request.url.path, error=error_code)

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    if isinstance(detail, dict):
        return send_envelope(status_code=exc.status_code, message=detail.get("message"), path=request.url.path, error=detail.get("error"))
    return send_envelope(status_code=exc.status_code, message=str(detail), path=request.url.path, error="HTTP Exception Error")

@app.exception_handler(Exception)
async def system_exception_handler(request: Request, exc: Exception):
    return send_envelope(status_code=500, message="Hệ thống đang gặp sự cố nghiêm trọng. Thử lại sau!", path=request.url.path, error="Internal Server Error")

@app.get("/tasks/search")
async def search_tasks(request: Request, keyword: Optional[str] = Query(None), status: Optional[str] = Query(None)):
    results = tasks_db.copy()
    
    if status:
        results = [t for t in results if t["status"].lower() == status.lower()]
        
    if keyword:
        try:
            pattern = re.compile(keyword, re.IGNORECASE)
            results = [t for t in results if pattern.search(t["title"]) or pattern.search(t["assignee"])]
        except re.error:
            results = [t for t in results if keyword.lower() in t["title"].lower() or keyword.lower() in t["assignee"].lower()]

    search_data = {
        "total": len(results),
        "tasks": [TaskPublicResponse(**t).model_dump() for t in results]
    }
    
    envelope = {
        "statusCode": 200,
        "message": "Tìm kiếm công việc nhóm thành công!",
        "data": search_data,
        "error": None,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "path": request.url.path
    }
    return JSONResponse(status_code=200, content=envelope)

@app.post("/tasks")
async def create_task(request: Request, data: TaskCreateSchema):
    for t in tasks_db:
        if t["title"].strip().lower() == data.title.strip().lower():
            raise HTTPException(status_code=400, detail={
                "message": "Lỗi: Tiêu đề công việc này đã tồn tại trong nhóm!",
                "error": "ERR-TASK-01: Task conflict: Title field values duplicates an existing record in the temporary database storage."
            })

    new_id = max([t["id"] for t in tasks_db], default=0) + 1
    new_task = {
        "id": new_id,
        "title": data.title.strip(),
        "description": data.description,
        "assignee": data.assignee.strip(),
        "priority": data.priority,
        "status": "todo",
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "internal_notes": "Ghi chú mặc định hệ thống"
    }
    tasks_db.append(new_task)
    return send_envelope(201, "Tạo mới công việc nhóm thành công!", request.url.path, data=new_task)

@app.get("/tasks/{task_id}")
async def get_task_detail(request: Request, task_id: int = Path(..., gt=0)):
    for t in tasks_db:
        if t["id"] == task_id:
            return send_envelope(200, "Lấy thông tin chi tiết công việc thành công!", request.url.path, data=t)
            
    raise HTTPException(status_code=404, detail={
        "message": "Lỗi: Không tìm thấy ID công việc yêu cầu trong hệ thống!",
        "error": "ERR-TASK-04: Resource missing error: Target task entity parameter [task_id] can not be located within current active database scope."
    })

@app.put("/tasks/{task_id}")
async def update_task(request: Request, data: TaskUpdateSchema, task_id: int = Path(..., gt=0)):
    if data.status not in ["todo", "in_progress", "done"]:
        raise HTTPException(status_code=400, detail={
            "message": "Lỗi: Trạng thái công việc cập nhật không đúng quy định!",
            "error": "ERR-TASK-03: Business logic error: Invalid task status value. Allowed enumerated selection list: ['todo', 'in_progress', 'done']."
        })

    for t in tasks_db:
        if t["id"] == task_id:
            t["title"] = data.title.strip()
            t["description"] = data.description
            t["assignee"] = data.assignee.strip()
            t["priority"] = data.priority
            t["status"] = data.status
            return send_envelope(200, "Cập nhật tiến độ công việc thành công!", request.url.path, data=t)

    raise HTTPException(status_code=404, detail={
        "message": "Lỗi: Không tìm thấy ID công việc yêu cầu trong hệ thống!",
        "error": "ERR-TASK-04: Resource missing error: Target task entity parameter [task_id] can not be located within current active database scope."
    })

@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(request: Request, task_id: int = Path(..., gt=0)):
    for index, t in enumerate(tasks_db):
        if t["id"] == task_id:
            tasks_db.pop(index)
            return None

    raise HTTPException(status_code=404, detail={
        "message": "Lỗi: Không tìm thấy ID công việc yêu cầu trong hệ thống!",
        "error": "ERR-TASK-04: Resource missing error: Target task entity parameter [task_id] can not be located within current active database scope."
    })

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)