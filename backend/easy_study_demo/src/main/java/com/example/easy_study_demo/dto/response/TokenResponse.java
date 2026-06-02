package com.example.easy_study_demo.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@Schema(description = "SSE 直连 Token 响应")
public class TokenResponse {

    @Schema(description = "访问令牌（UUID），用于前端直连 Python 引擎鉴权")
    private String token;

    @Schema(description = "Python 引擎 SSE 流式解析接口地址")
    private String pythonSseUrl;

    @Schema(description = "Token 过期时间（秒）")
    private Long expireSeconds;
}
