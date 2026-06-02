package com.example.easy_study_demo.controller;

import com.example.easy_study_demo.common.Result;
import com.example.easy_study_demo.dto.request.ProjectSubmitDTO;
import com.example.easy_study_demo.dto.response.ProjectImportResponse;
import com.example.easy_study_demo.dto.response.ProjectListItem;
import com.example.easy_study_demo.dto.response.TaskProgressResponse;
import com.example.easy_study_demo.dto.response.TokenResponse;
import com.example.easy_study_demo.service.IProjectService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.IOException;
import java.util.concurrent.*;

@Slf4j
@RestController
@RequestMapping("/api/v1/projects")
@RequiredArgsConstructor
@Tag(name = "项目管理接口", description = "项目导入、进度查询、文档生成")
public class ProjectController {

    private final IProjectService projectService;

    private static final long SSE_TIMEOUT_MS = 180_000L;
    private static final long HEARTBEAT_INTERVAL_S = 15L;
    private static final long POLL_INTERVAL_S = 3L;

    private final ScheduledExecutorService sseScheduler = Executors.newScheduledThreadPool(
            Runtime.getRuntime().availableProcessors(),
            r -> {
                Thread t = new Thread(r, "sse-scheduler");
                t.setDaemon(true);
                return t;
            }
    );

    private final ConcurrentHashMap<Long, SseEmitter> activeEmitters = new ConcurrentHashMap<>();

    @Operation(summary = "SSE 进度推送", description = "通过 SseEmitter 实时推送 AI 解析进度，3 分钟超时，15 秒心跳保活")
    @GetMapping(value = "/{projectId}/progress/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter streamProgress(
            @Parameter(description = "项目ID") @PathVariable Long projectId) {

        log.info("[SSE] 前端请求进度流, projectId={}", projectId);

        SseEmitter emitter = new SseEmitter(SSE_TIMEOUT_MS);

        SseEmitter oldEmitter = activeEmitters.put(projectId, emitter);
        if (oldEmitter != null) {
            oldEmitter.complete();
        }

        emitter.onCompletion(() -> {
            activeEmitters.remove(projectId, emitter);
            log.info("[SSE] 连接完成, projectId={}", projectId);
        });
        emitter.onTimeout(() -> {
            activeEmitters.remove(projectId, emitter);
            log.warn("[SSE] 连接超时, projectId={}", projectId);
        });
        emitter.onError(ex -> {
            activeEmitters.remove(projectId, emitter);
            log.warn("[SSE] 连接异常, projectId={}, error={}", projectId, ex.getMessage());
        });

        ScheduledFuture<?> heartbeatFuture = sseScheduler.scheduleAtFixedRate(
                () -> {
                    try {
                        emitter.send(SseEmitter.event().comment("keep-alive"));
                    } catch (IOException e) {
                        log.debug("[SSE] 心跳发送失败（连接可能已关闭）, projectId={}", projectId);
                    }
                },
                HEARTBEAT_INTERVAL_S, HEARTBEAT_INTERVAL_S, TimeUnit.SECONDS
        );

        ScheduledFuture<?> pollFuture = sseScheduler.scheduleAtFixedRate(
                () -> {
                    try {
                        TaskProgressResponse progress = projectService.queryProgress(projectId);
                        emitter.send(SseEmitter.event()
                                .name("progress")
                                .data(progress, MediaType.APPLICATION_JSON));

                        if ("SUCCESS".equalsIgnoreCase(progress.getStatus())
                                || "FAILED".equalsIgnoreCase(progress.getStatus())) {
                            log.info("[SSE] 任务终态, projectId={}, status={}", projectId, progress.getStatus());
                            heartbeatFuture.cancel(true);
                            activeEmitters.remove(projectId, emitter);
                            emitter.complete();
                        }
                    } catch (IOException e) {
                        log.debug("[SSE] 进度推送失败（连接可能已关闭）, projectId={}", projectId);
                        heartbeatFuture.cancel(true);
                        activeEmitters.remove(projectId, emitter);
                    } catch (Exception e) {
                        log.warn("[SSE] 查询进度异常, projectId={}, error={}", projectId, e.getMessage());
                    }
                },
                0, POLL_INTERVAL_S, TimeUnit.SECONDS
        );

        emitter.onCompletion(() -> pollFuture.cancel(true));
        emitter.onTimeout(() -> pollFuture.cancel(true));

        return emitter;
    }

    public void pushProgress(Long projectId, TaskProgressResponse progress) {
        SseEmitter emitter = activeEmitters.get(projectId);
        if (emitter == null) return;
        try {
            emitter.send(SseEmitter.event()
                    .name("progress")
                    .data(progress, MediaType.APPLICATION_JSON));
            if ("SUCCESS".equalsIgnoreCase(progress.getStatus())
                    || "FAILED".equalsIgnoreCase(progress.getStatus())) {
                activeEmitters.remove(projectId, emitter);
                emitter.complete();
            }
        } catch (IOException e) {
            activeEmitters.remove(projectId, emitter);
            log.debug("[SSE] 主动推送失败, projectId={}", projectId);
        }
    }

    @Operation(summary = "GitHub项目导入", description = "通过GitHub仓库链接导入项目，支持 action 参数控制执行模式")
    @PostMapping("/import/github")
    public Result<ProjectImportResponse> importFromGitHub(
            @Valid @RequestBody ProjectSubmitDTO dto,
            @Parameter(description = "是否强制重新解析（忽略重复检测）") @RequestParam(defaultValue = "false") Boolean force,
            @Parameter(description = "执行动作: new=全新执行, force=强制重跑, resume=断点续传") @RequestParam(defaultValue = "new") String action) {
        ProjectImportResponse response = projectService.importFromGitHub(dto, force, action);
        return Result.success(response);
    }

    @Operation(summary = "本地ZIP上传", description = "通过上传ZIP文件导入项目，支持 action 参数控制执行模式")
    @PostMapping(value = "/import/local", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public Result<ProjectImportResponse> importFromLocal(
            @RequestPart("file") MultipartFile file,
            @Parameter(description = "是否强制重新解析（忽略重复检测）") @RequestParam(defaultValue = "false") Boolean force,
            @Parameter(description = "执行动作: new=全新执行, force=强制重跑, resume=断点续传") @RequestParam(defaultValue = "new") String action) {
        ProjectImportResponse response = projectService.importFromZip(file, force, action);
        return Result.success(response);
    }

    @Operation(summary = "查询解析进度", description = "根据 projectId 查询 AI 解析任务的实时进度，代理 Python 引擎的进度接口")
    @GetMapping("/tasks/{projectId}/progress")
    public Result<TaskProgressResponse> queryProgress(
            @Parameter(description = "项目ID") @PathVariable Long projectId) {
        TaskProgressResponse response = projectService.queryProgress(projectId);
        return Result.success(response);
    }

    @Operation(summary = "生成SSE直连Token", description = "为前端生成访问Python引擎的临时Token，存入Redis，返回SSE连接地址")
    @PostMapping("/{projectId}/generate-token")
    public Result<TokenResponse> generateToken(@PathVariable Long projectId) {
        TokenResponse response = projectService.generateSseToken(projectId);
        return Result.success(response);
    }

    @Operation(summary = "获取项目列表", description = "获取所有项目的列表，按创建时间倒序排列")
    @GetMapping("/list")
    public Result<java.util.List<ProjectListItem>> getProjectList() {
        java.util.List<ProjectListItem> list = projectService.getProjectList();
        return Result.success(list);
    }

    @Operation(summary = "删除项目", description = "删除项目及其关联的磁盘文件和数据库记录")
    @DeleteMapping("/{projectId}")
    public Result<Void> deleteProject(@PathVariable Long projectId) {
        projectService.deleteProject(projectId);
        return Result.success(null);
    }
}
