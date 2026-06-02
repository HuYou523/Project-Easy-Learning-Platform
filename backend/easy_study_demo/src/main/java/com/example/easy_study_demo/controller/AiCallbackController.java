package com.example.easy_study_demo.controller;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.example.easy_study_demo.common.Result;
import com.example.easy_study_demo.dto.ai.AiCallbackRequest;
import com.example.easy_study_demo.entity.AiParseTask;
import com.example.easy_study_demo.service.IProjectTutorService;
import io.swagger.v3.oas.annotations.Operation;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.*;

import java.time.LocalDateTime;

@Slf4j
@RestController
@RequestMapping("/api/callback/ai")
@RequiredArgsConstructor
public class AiCallbackController {

    private final IProjectTutorService projectTutorService;

    @Operation(summary = "AI引擎任务结果回调", description = "接收Python引擎处理完成后的回调通知，更新任务状态和结果路径")
    @PostMapping("/task-result")
    public Result<Void> taskResult(@Valid @RequestBody AiCallbackRequest request) {
        log.info("========================================");
        log.info("[AI回调] 收到Python引擎回调通知");
        log.info("[AI回调] pythonTaskId={}", request.getPythonTaskId());
        log.info("[AI回调] status={}", request.getStatus());
        log.info("[AI回调] progress={}", request.getProgress());
        log.info("[AI回调] resultPath={}", request.getFilePath());
        log.info("[AI回调] errorMessage={}", request.getErrorMessage());
        log.info("========================================");

        AiParseTask task = projectTutorService.getOne(
                new LambdaQueryWrapper<AiParseTask>()
                        .eq(AiParseTask::getPythonTaskId, request.getPythonTaskId())
                        .last("LIMIT 1"));

        if (task == null) {
            log.error("[AI回调] 未找到对应任务, pythonTaskId={}", request.getPythonTaskId());
            return Result.error("未找到对应任务: " + request.getPythonTaskId());
        }

        log.info("[AI回调] 查询到任务, id={}, 当前状态={}", task.getId(), task.getStatus());

        task.setStatus(request.getStatus());
        if (request.getProgress() != null) {
            task.setProgress(request.getProgress());
        }
        if (request.getFilePath() != null) {
            task.setDocResultPath(request.getFilePath());
        }
        if (request.getErrorMessage() != null) {
            task.setErrorMessage(request.getErrorMessage());
        }
        task.setUpdateTime(LocalDateTime.now());

        projectTutorService.updateById(task);

        log.info("[AI回调] 任务状态已更新, id={}, status={}, progress={}",
                task.getId(), task.getStatus(), task.getProgress());

        if ("success".equalsIgnoreCase(request.getStatus())) {
            log.info("[AI回调] 任务完成, id={}, docResultPath={}", task.getId(), task.getDocResultPath());
        } else if ("failed".equalsIgnoreCase(request.getStatus())) {
            log.warn("[AI回调] 任务失败, id={}, errorMessage={}", task.getId(), request.getErrorMessage());
        }

        return Result.success();
    }
}
