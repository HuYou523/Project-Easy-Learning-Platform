package com.example.easy_study_demo.service;

import com.baomidou.mybatisplus.extension.service.IService;
import com.example.easy_study_demo.entity.AiParseTask;

public interface IProjectTutorService extends IService<AiParseTask> {

    AiParseTask createAndSubmitTask(Long projectId, String repoUrl);
}
