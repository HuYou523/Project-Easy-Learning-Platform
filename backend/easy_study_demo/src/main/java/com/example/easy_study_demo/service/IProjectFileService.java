package com.example.easy_study_demo.service;

import com.example.easy_study_demo.dto.response.FileDetailResponse;
import com.example.easy_study_demo.dto.response.FileWorkspaceDetailDTO;
import com.example.easy_study_demo.dto.response.WorkspaceInitResponseDTO;
import com.example.easy_study_demo.entity.ProjectFile;
import com.baomidou.mybatisplus.extension.service.IService;

public interface IProjectFileService extends IService<ProjectFile> {

    FileDetailResponse getFileDetail(Long projectId, String filePath);

    WorkspaceInitResponseDTO getWorkspaceInitData(Long projectId);

    FileWorkspaceDetailDTO getFileWorkspaceDetail(Long projectId, Long fileId);
}
