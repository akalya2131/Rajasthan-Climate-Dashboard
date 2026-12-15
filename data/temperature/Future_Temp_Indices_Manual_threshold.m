clc;
clear all;

% Define the file paths for the Excel sheets
maxTempFile = "E:\GCM_work\CMIP6_ Data_raw_&_Final\Daily_Ensemble_Temperature_Lumped_GCM\SSP585_Daily_Ensemble_Tmax_Lumped_2015_2100_input_indices.xlsx";
minTempFile = "E:\GCM_work\CMIP6_ Data_raw_&_Final\Daily_Ensemble_Temperature_Lumped_GCM\SSP585_Daily_Ensemble_Tmin_Lumped_2015_2100_input_indices.xlsx";
thresholdFile = "E:\GCM_work\CMIP6_ Data_raw_&_Final\Daily_Ensemble_Temperature_Lumped_GCM\Temperature_Percentile_Thresholds_2001_2025.xlsx";
% Define the sheet names
maxTempSheet = 'Tmax';
minTempSheet = 'Tmin';

% Load data
maxTempData = readmatrix(maxTempFile, 'Sheet', maxTempSheet);
minTempData = readmatrix(minTempFile, 'Sheet', minTempSheet);

% Extract dates and temperature values
yearsMax = maxTempData(:, 1);
monthsMax = maxTempData(:, 2);
datesMax = maxTempData(:, 3);
tempsMax = maxTempData(:, 4:end);

yearsMin = minTempData(:, 1);
monthsMin = minTempData(:, 2);
datesMin = minTempData(:, 3);
tempsMin = minTempData(:, 4:end);

% Validate date alignment
if ~isequal(yearsMax, yearsMin) || ~isequal(monthsMax, monthsMin) || ~isequal(datesMax, datesMin)
    error('Mismatch in date columns between Tmax and Tmin files.');
end

% Get unique years and number of grid points
uniqueYears = unique(yearsMax);
numYears = length(uniqueYears);
numGrids = size(tempsMax, 2);

% Initialize index matrices
Tmax = zeros(numYears, numGrids);
Tmin = zeros(numYears, numGrids);
Tavg = zeros(numYears, numGrids);
DTR = zeros(numYears, numGrids);
T90p = zeros(numYears, numGrids);
T10p = zeros(numYears, numGrids);
Tsumm = zeros(numYears, numGrids);
Twin = zeros(numYears, numGrids);
T40D = nan(numYears, numGrids);
T10D = nan(numYears, numGrids);

% Define summer and winter months
summerMonths = [3, 4, 5];
winterMonths = [12, 1, 2];

% Daily average temperature
TavgDaily = (tempsMax + tempsMin) / 2;

%% Read percentile thresholds from existing Excel file

%% Read percentile thresholds from existing Excel file

threshold = readmatrix(thresholdFile, ...
    'Sheet', 'Thresholds', 'Range', 'A2:B42');

T90_threshold = threshold(:,1);   % Column A: T90 threshold
T10_threshold = threshold(:,2);   % Column B: T10 threshold

% Ensure thresholds are row vectors
T90_threshold = T90_threshold(:)';
T10_threshold = T10_threshold(:)';

% Validate number of districts
if length(T90_threshold) ~= numGrids
    error('T90 threshold count does not match temperature data.');
end

fprintf('T90 and T10 thresholds successfully read from threshold file.\n');

% Calculate yearly indices
for y = 1:numYears
    year = uniqueYears(y);
    yearIndices = yearsMax == year;
    
    maxTempYear = tempsMax(yearIndices, :);
    minTempYear = tempsMin(yearIndices, :);
    monthsYear = monthsMax(yearIndices);
    TavgYear = TavgDaily(yearIndices, :);

    for grid = 1:numGrids
        Tmax(y, grid) = mean(maxTempYear(:, grid), 'omitnan');
        Tmin(y, grid) = mean(minTempYear(:, grid), 'omitnan');
        Tavg(y, grid) = mean(TavgYear(:, grid), 'omitnan');
        DTR(y, grid) = mean(maxTempYear(:, grid) - minTempYear(:, grid), 'omitnan');

        % Summer mean Tmax
        summerIdx = ismember(monthsYear, summerMonths);
        Tsumm(y, grid) = mean(maxTempYear(summerIdx, grid), 'omitnan');

        % Winter mean Tmin
        winterIdx = ismember(monthsYear, winterMonths);
        Twin(y, grid) = mean(minTempYear(winterIdx, grid), 'omitnan');
    end

    % Count number of days for each index
    T90p(y, :) = sum(maxTempYear > T90_threshold, 1, 'omitnan');
    T10p(y, :) = sum(minTempYear < T10_threshold, 1, 'omitnan');
    % Count of extreme days
    T40D(y, :) = sum(maxTempYear >= 40, 1, 'omitnan');
    T10D(y, :) = sum(minTempYear <= 10, 1, 'omitnan');
end

%% Save all outputs
outputFile = "E:\GCM_work\CMIP6_ Data_raw_&_Final\Daily_Ensemble_Temperature_Lumped_GCM\SSP_585_Temperature_Indices_2015_2100.xlsx";

writematrix(Tmax,  outputFile, 'Sheet', 'Tmax');
writematrix(Tmin,  outputFile, 'Sheet', 'Tmin');
writematrix(Tavg,  outputFile, 'Sheet', 'Tavg');
writematrix(DTR,   outputFile, 'Sheet', 'DTR');
writematrix(T90p,  outputFile, 'Sheet', 'T90p');
writematrix(T10p,  outputFile, 'Sheet', 'T10p');
writematrix(Tsumm, outputFile, 'Sheet', 'Tsumm');
writematrix(Twin,  outputFile, 'Sheet', 'Twin');
writematrix(T40D,  outputFile, 'Sheet', 'T40D');
writematrix(T10D,  outputFile, 'Sheet', 'T10D');

% Save thresholds for reference
writematrix(T90_threshold, outputFile, 'Sheet', 'T90_Threshold');
writematrix(T10_threshold, outputFile, 'Sheet', 'T10_Threshold');

%% Summary
fprintf('Summary of Tavg: Min = %.2f, Max = %.2f, Mean = %.2f\n', ...
    min(Tavg(:)), max(Tavg(:)), mean(Tavg(:), 'omitnan'));

fprintf('Summary of T90p: Min = %.2f%%, Max = %.2f%%, Mean = %.2f%%\n', ...
    min(T90p(:)), max(T90p(:)), mean(T90p(:), 'omitnan'));

fprintf('Summary of T10p: Min = %.2f%%, Max = %.2f%%, Mean = %.2f%%\n', ...
    min(T10p(:)), max(T10p(:)), mean(T10p(:), 'omitnan'));

disp('All temperature indices computed and saved successfully.');
