clc
clear all
close all
tic
filename= "E:\GCM_work\CMIP6_ Data_raw_&_Final\Daily_Ensemble_Rainfall_Lumped_GCM\SSP245_Daily_Ensemble_Rainfall_Lumped_2015_2100_input_indices.xlsx";
data= xlsread(filename);
%% Read threshold file
threshold = xlsread("E:\GCM_work\CMIP6_ Data_raw_&_Final\Daily_Ensemble_Rainfall_Lumped_GCM\Rainfall_Threshold_R99_R95_2001-2025_districtwise.xlsx", 'Threshold', 'A2:B42');

R95p_threshold = threshold(:,1);   % First column
R99p_threshold = threshold(:,2);   % Second column
[m,n] = size(data);
year = unique(data(:,1));
xl = length(year); 
jx=0;
for yr = year(1):year(xl)
    disp(yr)
    jx=jx+1;
    A=data(find(data(:,1)==yr),:); %extract data for each year for IMD data
    BB=A(:,4:end); %columns correspond to each grid point
    [mo,no]=size(BB);
for j=1:no
    clear iy 
    disp(j)
    
    %%RD=No. of days when rainfall>=2.5mm
    iy=find(BB(:,j)>=2.5);
    RF=BB(iy,j);
    RF1 = BB(find(BB(:,j)>=2.5));
    RD(jx,j) = length(RF);

    %%PRCP=annual total rainfall
    PRCP(jx,j) = sum(RF);

    %%C=Rx1day=Annual maximum 1-day rainfall
    C(jx,j)=max(BB(:,j));

    %D=R5xday=Annual maximum consecutive 5-day rainfall
    R5x=movsum(BB(:,j),5);
    D(jx,j)=max(R5x);

    % New: R3xday = Annual maximum consecutive 3-day rainfall
    R3x=movsum(BB(:,j),3);
    Rx3day(jx,j)=max(R3x);

    %SD=SImple daily intensity index = PRCP/RD
    SD(jx,j)= sum(RF)/length(RF);

    %RH= No. of heavy rainy days
    RH1=find(BB(:,j) >= 64.5);
    RH(jx,j)=length(RH1);

    %RM= No. of moderate rainy days
    RM1=find(BB(:,j) >= 7.5 & BB(:,j) <= 64.5);
    RM(jx,j)=length(RM1);
  
    %RL= No. of low rainy days
    RL1=find(BB(:,j) >= 2.5 & BB(:,j) <= 7.5);
    RL(jx,j)=length(RL1);
    
    %%check percentile values in excel
 % R95p threshold calculated from the reference period
R95p = R95p_threshold(j);
iy = find(BB(:,j) >= R95p);
E1 = BB(iy,:);
E(jx,j) = sum(E1(:,j));

% R99p threshold calculated from the reference period
R99p = R99p_threshold(j);
iy = find(BB(:,j) >= R99p);
F1 = BB(iy,:);
F(jx,j) = sum(F1(:,j));

    % CWD = Maximum consecutive wet days (rainfall >= 2.5 mm)
wet = BB(:,j) >= 2.5;

wet_diff = diff([0; wet; 0]);
wet_start = find(wet_diff == 1);
wet_end = find(wet_diff == -1) - 1;

if ~isempty(wet_start)
    CWD(jx,j) = max(wet_end - wet_start + 1);
else
    CWD(jx,j) = 0;
end


% CDD = Maximum consecutive dry days (rainfall < 2.5 mm)
dry = BB(:,j) < 2.5;

dry_diff = diff([0; dry; 0]);
dry_start = find(dry_diff == 1);
dry_end = find(dry_diff == -1) - 1;

if ~isempty(dry_start)
    CDD(jx,j) = max(dry_end - dry_start + 1);
else
    CDD(jx,j) = 0;
end

   end 
 %% 
 
filename1= "E:\GCM_work\CMIP6_ Data_raw_&_Final\Daily_Ensemble_Rainfall_Lumped_GCM\SSP_245_Rainfall_indices_districwise.xlsx";                                 %% "C:\GRD\RF.xlsx"

xlswrite(filename1,PRCP, 'PRCP', 'A1');
xlswrite(filename1,C, 'Rx1day', 'A1');
xlswrite(filename1,D, 'Rx5day', 'A1');
xlswrite(filename1,Rx3day, 'Rx3day', 'A1');
xlswrite(filename1,RD, 'RD', 'A1');
xlswrite(filename1,SD, 'SD', 'A1');
xlswrite(filename1,RH, 'Rheavy', 'A1');
xlswrite(filename1,RM, 'Rmod', 'A1');
xlswrite(filename1,RL, 'Rlight', 'A1');
xlswrite(filename1,E, 'R95p', 'A1');
xlswrite(filename1,F, 'R99p', 'A1');
xlswrite(filename1,CWD, 'CWD', 'A1');
xlswrite(filename1,CDD, 'CDD', 'A1');

end   
toc
  

    
