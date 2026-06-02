package com.example.easy_study_demo.controller;

import com.example.easy_study_demo.common.Result;
import com.example.easy_study_demo.config.ProjectStorageConfig;
import com.example.easy_study_demo.dto.response.FileDetailResponse;
import com.example.easy_study_demo.dto.response.FileWorkspaceDetailDTO;
import com.example.easy_study_demo.dto.response.WorkspaceInitResponseDTO;
import com.example.easy_study_demo.entity.ProjectFile;
import com.example.easy_study_demo.service.IProjectFileService;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;

@Slf4j
@RestController
@RequestMapping("/api/v1/projects/{projectId}/files")
@RequiredArgsConstructor
@Tag(name = "项目文件接口", description = "项目源码文件列表，用于双屏联动阅读")
public class ProjectFileController {

    private final IProjectFileService projectFileService;
    private final ProjectStorageConfig storageConfig;

    private static final Set<String> SOURCE_EXTENSIONS = Set.of(
            ".py", ".java", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".c", ".cpp", ".h", ".hpp",
            ".rb", ".php", ".swift", ".kt", ".scala", ".vue", ".svelte", ".html", ".css", ".scss",
            ".less", ".sql", ".sh", ".bash", ".yaml", ".yml", ".json", ".xml", ".md", ".dart", ".lua");

    @Operation(summary = "获取项目文件列表", description = "根据projectId获取项目源码文件列表，支持按重要性排序；若数据库无记录则自动扫描源码目录")
    @GetMapping
    public Result<List<ProjectFile>> getProjectFiles(
            @Parameter(description = "项目ID") @PathVariable Long projectId) {
        LambdaQueryWrapper<ProjectFile> wrapper = new LambdaQueryWrapper<ProjectFile>()
                .eq(ProjectFile::getProjectId, projectId)
                .orderByDesc(ProjectFile::getImportanceLevel)
                .orderByAsc(ProjectFile::getFilePath);
        List<ProjectFile> files = projectFileService.list(wrapper);

        if (files.isEmpty()) {
            log.info("[ProjectFile] 数据库无文件记录，自动扫描源码目录, projectId={}", projectId);
            files = scanAndSaveSourceFiles(projectId);
        }

        return Result.success(files);
    }

    @Operation(summary = "获取文件详情（沉浸式学习数据聚合）", description = "同时返回原始源码、结构化解析语料（逻辑块+行号绑定）、概要信息、FAQ列表，支撑前端双屏阅读器")
    @GetMapping("/detail")
    public Result<FileDetailResponse> getFileDetail(
            @Parameter(description = "项目ID") @PathVariable Long projectId,
            @Parameter(description = "文件相对路径") @RequestParam String filePath) {
        log.info("[FileDetail] 请求文件详情: projectId={}, filePath={}", projectId, filePath);
        FileDetailResponse detail = projectFileService.getFileDetail(projectId, filePath);
        return Result.success(detail);
    }

    @Operation(summary = "工作区初始化数据", description = "一次请求获取项目基础信息、全局总览 Markdown、文件扁平列表，前端三栏布局首次加载专用")
    @GetMapping("/workspace/init")
    public Result<WorkspaceInitResponseDTO> getWorkspaceInit(
            @Parameter(description = "项目ID") @PathVariable Long projectId) {
        log.info("[WorkspaceInit] 请求工作区初始化数据: projectId={}", projectId);
        WorkspaceInitResponseDTO data = projectFileService.getWorkspaceInitData(projectId);
        return Result.success(data);
    }

    @Operation(summary = "文件工作区详情", description = "根据 fileId 聚合源码、概要、逻辑分块、FAQ，前端右侧 AI 解析面板专用")
    @GetMapping("/workspace/files/{fileId}")
    public Result<FileWorkspaceDetailDTO> getFileWorkspaceDetail(
            @Parameter(description = "项目ID") @PathVariable Long projectId,
            @Parameter(description = "文件ID") @PathVariable Long fileId) {
        log.info("[FileWorkspaceDetail] 请求文件工作区详情: projectId={}, fileId={}", projectId, fileId);
        FileWorkspaceDetailDTO detail = projectFileService.getFileWorkspaceDetail(projectId, fileId);
        return Result.success(detail);
    }

    private List<ProjectFile> scanAndSaveSourceFiles(Long projectId) {
        String sourcePath = storageConfig.getSourcePath(projectId);
        Path sourceDir = Paths.get(sourcePath).toAbsolutePath().normalize();

        if (!Files.exists(sourceDir) || !Files.isDirectory(sourceDir)) {
            log.warn("[ProjectFile] 源码目录不存在: {}", sourceDir);
            return List.of();
        }

        try (Stream<Path> walk = Files.walk(sourceDir)) {
            List<Path> sourceFiles = walk
                    .filter(Files::isRegularFile)
                    .filter(p -> {
                        String name = p.getFileName().toString().toLowerCase();
                        int dotIdx = name.lastIndexOf('.');
                        return dotIdx >= 0 && SOURCE_EXTENSIONS.contains(name.substring(dotIdx));
                    })
                    .sorted()
                    .collect(Collectors.toList());

            log.info("[ProjectFile] 扫描到 {} 个源码文件", sourceFiles.size());

            for (Path file : sourceFiles) {
                String relativePath = sourceDir.relativize(file).toString().replace('\\', '/');
                String fileName = file.getFileName().toString().toLowerCase();
                String role = guessRole(fileName, relativePath);
                String importance = guessImportance(relativePath);

                ProjectFile projectFile = new ProjectFile();
                projectFile.setProjectId(projectId);
                projectFile.setFilePath(relativePath);
                projectFile.setRole(role);
                projectFile.setImportanceLevel(importance);
                projectFile.setCreatedAt(LocalDateTime.now());
                projectFileService.save(projectFile);
            }

            LambdaQueryWrapper<ProjectFile> wrapper = new LambdaQueryWrapper<ProjectFile>()
                    .eq(ProjectFile::getProjectId, projectId)
                    .orderByDesc(ProjectFile::getImportanceLevel)
                    .orderByAsc(ProjectFile::getFilePath);
            return projectFileService.list(wrapper);

        } catch (IOException e) {
            log.error("[ProjectFile] 扫描源码目录失败: {}", sourceDir, e);
            return List.of();
        }
    }

    private String guessRole(String fileName, String relativePath) {
        if (fileName.contains("main") || fileName.contains("app") || fileName.contains("index")) {
            return "启动入口";
        }
        if (fileName.contains("config") || fileName.contains("setting")) {
            return "配置文件";
        }
        if (fileName.contains("route") || fileName.contains("controller") || fileName.contains("api")) {
            return "核心路由";
        }
        if (fileName.contains("service") || fileName.contains("handler")) {
            return "业务服务";
        }
        if (fileName.contains("model") || fileName.contains("entity") || fileName.contains("dto")) {
            return "数据模型";
        }
        if (fileName.contains("util") || fileName.contains("helper") || fileName.contains("tool")) {
            return "工具类";
        }
        if (fileName.contains("test") || fileName.contains("spec")) {
            return "测试文件";
        }
        return "核心模块";
    }

    private String guessImportance(String relativePath) {
        String lower = relativePath.toLowerCase();
        if (lower.contains("test") || lower.contains("__pycache__") || lower.contains(".git")) {
            return "低";
        }
        if (lower.contains("main") || lower.contains("app") || lower.contains("index")
                || lower.contains("controller") || lower.contains("service")
                || lower.contains("route") || lower.contains("api")) {
            return "高";
        }
        return "中";
    }
}
