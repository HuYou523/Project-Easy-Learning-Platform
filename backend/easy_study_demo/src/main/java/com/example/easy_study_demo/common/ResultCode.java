package com.example.easy_study_demo.common;

import lombok.Getter;

@Getter
public enum ResultCode {

    SUCCESS(200, "操作成功"),
    ERROR(500, "操作失败"),

    PARAM_ERROR(400, "参数错误"),
    UNAUTHORIZED(401, "未授权"),
    FORBIDDEN(403, "禁止访问"),
    NOT_FOUND(404, "资源不存在"),

    PROJECT_NOT_FOUND(1001, "项目不存在"),
    PROJECT_PARSE_ERROR(1002, "项目解析失败"),
    PROJECT_ALREADY_EXISTS(1003, "项目已存在"),

    FILE_NOT_FOUND(2001, "文件不存在"),
    FILE_PARSE_ERROR(2002, "文件解析失败"),

    AI_SERVICE_ERROR(3001, "AI服务异常"),
    AI_TIMEOUT_ERROR(3002, "AI服务超时");

    private final Integer code;
    private final String message;

    ResultCode(Integer code, String message) {
        this.code = code;
        this.message = message;
    }
}
