package com.example.easy_study_demo.common.exception;

import com.example.easy_study_demo.common.ResultCode;
import lombok.Getter;

@Getter
public class AiServiceException extends RuntimeException {

    private Integer code;
    private String message;

    public AiServiceException(String message) {
        super(message);
        this.code = ResultCode.AI_SERVICE_ERROR.getCode();
        this.message = message;
    }

    public AiServiceException(ResultCode resultCode, String message) {
        super(message);
        this.code = resultCode.getCode();
        this.message = message;
    }
}
