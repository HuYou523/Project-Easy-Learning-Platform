package com.example.easy_study_demo.controller;

import com.example.easy_study_demo.common.Result;
import com.example.easy_study_demo.dto.response.DocNode;
import com.example.easy_study_demo.dto.response.DualPaneData;
import com.example.easy_study_demo.service.IProjectDocService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/v1/projects/{projectId}/docs")
@RequiredArgsConstructor
@Tag(name = "项目文档接口", description = "AI引擎生成的项目学习文档读取")
public class ProjectDocController {

    private final IProjectDocService projectDocService;

    @Operation(summary = "获取文档目录树", description = "根据projectId获取AI生成的文档目录树结构")
    @GetMapping("/tree")
    public Result<List<DocNode>> getDocTree(
            @Parameter(description = "项目ID") @PathVariable Long projectId) {
        List<DocNode> tree = projectDocService.getDocTree(projectId);
        return Result.success(tree);
    }

    @Operation(summary = "读取文档内容", description = "根据相对路径读取AI生成的Markdown文档内容")
    @GetMapping("/content")
    public Result<String> getDocContent(
            @Parameter(description = "项目ID") @PathVariable Long projectId,
            @Parameter(description = "文件相对路径，如 02_Modules/auth.md") @RequestParam String path) {
        String content = projectDocService.getDocContent(projectId, path);
        return Result.success(content);
    }

    @Operation(summary = "获取双屏联动数据", description = "根据fileId获取源码和代码逻辑分块，用于双屏联动阅读")
    @GetMapping("/files/{fileId}/dual-pane")
    public Result<DualPaneData> getDualPaneData(
            @Parameter(description = "项目ID") @PathVariable Long projectId,
            @Parameter(description = "文件ID") @PathVariable Long fileId) {
        DualPaneData data = projectDocService.getDualPaneData(projectId, fileId);
        return Result.success(data);
    }

    @Operation(summary = "读取源码文件", description = "根据fileId读取项目源码文件内容")
    @GetMapping("/files/{fileId}/source")
    public Result<String> getSourceCode(
            @Parameter(description = "项目ID") @PathVariable Long projectId,
            @Parameter(description = "文件ID") @PathVariable Long fileId) {
        String source = projectDocService.getSourceCode(projectId, fileId);
        return Result.success(source);
    }
}
