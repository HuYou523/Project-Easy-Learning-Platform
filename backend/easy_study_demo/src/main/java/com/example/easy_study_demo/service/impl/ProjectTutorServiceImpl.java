package com.example.easy_study_demo.service.impl;

import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.example.easy_study_demo.client.AiEngineClient;
import com.example.easy_study_demo.entity.AiParseTask;
import com.example.easy_study_demo.mapper.AiParseTaskMapper;
import com.example.easy_study_demo.service.IProjectTutorService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;

@Slf4j
@Service
@RequiredArgsConstructor
public class ProjectTutorServiceImpl extends ServiceImpl<AiParseTaskMapper, AiParseTask> implements IProjectTutorService {

    private final AiEngineClient aiEngineClient;

    @Override
    public AiParseTask createAndSubmitTask(Long projectId, String repoUrl) {
        log.info("[ProjectTutor] 创建AI解析任务, projectId={}, repoUrl={}", projectId, repoUrl);

        AiParseTask task = new AiParseTask();
        task.setProjectId(projectId);
        task.setUserId(null);
        task.setRepoUrl(repoUrl);
        task.setStatus("PENDING");
        task.setProgress(0);
        task.setCreateTime(LocalDateTime.now());
        task.setUpdateTime(LocalDateTime.now());
        save(task);

        log.info("[ProjectTutor] 任务已入库, id={}, status=PENDING", task.getId());

        submitToAiEngine(task);

        return task;
    }

    @Async("asyncTaskExecutor")
    public void submitToAiEngine(AiParseTask task) {
        log.info("[ProjectTutor] 异步提交任务到AI引擎, taskId={}, repoUrl={}", task.getId(), task.getRepoUrl());

        try {
            String pythonTaskId = aiEngineClient.submitAnalyzeTask(task.getRepoUrl(), String.valueOf(task.getProjectId()), "new");

            task.setPythonTaskId(pythonTaskId);
            task.setStatus("RUNNING");
            task.setUpdateTime(LocalDateTime.now());
            updateById(task);

            log.info("[ProjectTutor] 任务已提交到AI引擎, taskId={}, pythonTaskId={}, status=RUNNING",
                    task.getId(), pythonTaskId);

        } catch (Exception e) {
            log.error("[ProjectTutor] 提交AI引擎失败, taskId={}", task.getId(), e);

            task.setStatus("FAILED");
            task.setErrorMessage("AI引擎调用失败: " + e.getMessage());
            task.setUpdateTime(LocalDateTime.now());
            updateById(task);

            log.info("[ProjectTutor] 任务状态已更新为FAILED, taskId={}", task.getId());
        }
    }
}
