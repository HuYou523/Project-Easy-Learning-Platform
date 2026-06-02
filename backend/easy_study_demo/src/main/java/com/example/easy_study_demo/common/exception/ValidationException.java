package com.example.easy_study_demo.common.exception;

import lombok.Getter;

import java.util.List;

@Getter
public class ValidationException extends RuntimeException {

    private Integer code = 400;
    private String message;
    private List<String> errors;

    public ValidationException(String message) {
        super(message);
        this.message = message;
    }

    public ValidationException(List<String> errors) {
        super(String.join(", ", errors));
        this.message = String.join(", ", errors);
        this.errors = errors;
    }

    public ValidationException(String fieldName, String errorMessage) {
        super(fieldName + ": " + errorMessage);
        this.message = fieldName + ": " + errorMessage;
    }
}
