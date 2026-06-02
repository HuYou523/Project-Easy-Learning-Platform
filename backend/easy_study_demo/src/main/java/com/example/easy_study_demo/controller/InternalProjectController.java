package com.example.easy_study_demo.controller;

import com.example.easy_study_demo.common.Result;
import com.example.easy_study_demo.dto.request.CompleteRequestDTO;
import com.example.easy_study_demo.service.IProjectService;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

/**
 * 内部回调接口 - 供 Python AI 引擎解析完成后回调 Java 后端
 * <p>
 * 路径前缀 /internal/ 表示仅限服务间调用，不对外暴露
 *
 * @author Developer
 * @since 2026-04-04
 */
@RestController
@RequestMapping("/internal/api/projects")
@RequiredArgsConstructor
public class InternalProjectController {

    private final IProjectService projectService;

    @Operation(summary = "Python引擎解析完成回调", description = "接收Python引擎返回的Markdown文档，落库并更新项目状态")
    @PostMapping("/{projectId}/complete")
    public Result<Void> completeParse(
            @PathVariable Long projectId,
            @Valid @RequestBody CompleteRequestDTO dto) {
        projectService.completeParse(projectId, dto);
        return Result.success();
    }
}
