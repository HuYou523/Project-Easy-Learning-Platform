package com.example.easy_study_demo.service.impl;

import com.example.easy_study_demo.entity.FileSummary;
import com.example.easy_study_demo.mapper.FileSummaryMapper;
import com.example.easy_study_demo.service.IFileSummaryService;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import org.springframework.stereotype.Service;

@Service
public class FileSummaryServiceImpl extends ServiceImpl<FileSummaryMapper, FileSummary> implements IFileSummaryService {
}
