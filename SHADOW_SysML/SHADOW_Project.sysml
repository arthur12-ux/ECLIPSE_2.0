package SHADOW_Project {
    private import SysML::*;
    private import SI::*;
    private import ISQBase::*;
    private import ScalarValues::*;
    
    attribute def timeValue;
    attribute def lengthValue;
    attribute def axisOrientation;
    attribute def angularValue;
    attribute def geometryType;
    attribute def materialType;
    attribute def massValue;
    attribute def molarMassValue;
    attribute def gravityValue;
    attribute def energyValue;
    attribute def powerRateValue;
    attribute def processingRateValue;
    attribute def conversionEfficiencyValue;
    attribute def regHeadGradeValue;
    attribute def multiplierValue;
    attribute def energyConversionValue;

    attribute def dimensions {
        attribute length : lengthValue;
        attribute width : lengthValue;
        attribute height : lengthValue;
        attribute volume = length * width * height;
        attribute upAxis : axisOrientation;
        attribute X : lengthValue;
        attribute Y : lengthValue;
        attribute Z : lengthValue;
    }

    part def LSP1 {
        attribute LSP1Dimensions : dimensions;
        attribute missionDuration : timeValue;
    }

    part def HabitationModule {
        attribute HabitationModuleDimensions : dimensions; 
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute constantPowerRate : powerRateValue;
        attribute totalEnergyConsumed : energyValue;
    }

    part def ISRUPlant {
        attribute ISRUPlantDimensions : dimensions;
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute waterMolarMass : molarMassValue;
        attribute ilmeniteMolarMass : molarMassValue;
        attribute oxygenMolarMass : molarMassValue;

        attribute excavationEnergyCoeff : Real;
        attribute transportEnergyCoeff : Real;
        attribute reactorEnergyCoeff : Real;
        attribute electrolysisEnergyCoeff : Real;
        attribute liquefactionEnergyCoeff : Real;

        attribute processingRate : processingRateValue;
        attribute conversionEfficiency : conversionEfficiencyValue;
        attribute regHeadGrade : regHeadGradeValue;
        attribute ilmeniteRecoveryFraction : Real;
        attribute beneficiationRegolithMultiplier : multiplierValue;
        attribute waterRecoveryFraction : Real;
        attribute joulesPerKWh : energyConversionValue;
        attribute lunarGravity : gravityValue;
        attribute LOXStored : massValue;
        attribute totalEnergyConsumed : energyValue;
        attribute liftHeight : lengthValue;
        attribute gangueTransportDistance : lengthValue;
    }

    part def LaunchLandingZone {
        attribute LaunchLandingZoneDimensions : dimensions; 
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute loxCapacity : massValue;
        attribute loxStored : massValue;
        attribute utilitiesPowerRate : powerRateValue;
        attribute totalEnergyConsumed : energyValue;
        attribute chillingPowerPerKgLox : Real;
    }

    part def PropellantDepot {
        attribute PropellantDepotDimensions : dimensions; 
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute rX_deg : angularValue;
        attribute rY_deg : angularValue;
        attribute rZ_deg : angularValue;
    }

    part def SolarPowerSystem {
        attribute SolarPowerSystemDimensions : dimensions; 
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute powerOutput : powerRateValue;
        attribute powerDegradationFactor : Real;
        attribute batteryCapacity : energyValue;
        attribute batteryDegradationFactor : Real;
        attribute batteryCharge : energyValue;
        attribute totalEnergyGenerated : energyValue;
        attribute totalEnergyFromBattery : energyValue;
    }

    part def ISRUExcavation {
        attribute ISRUExcavationDimensions : dimensions;
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute rX_deg : angularValue;
        attribute rY_deg : angularValue;
        attribute rZ_deg : angularValue;

        attribute excavationEnergyCoeff : Real;
    }

    part def Rover {
        attribute RoverDimensions : dimensions;
        attribute geometry : geometryType;
        attribute material : materialType;

        attribute batteryCapacity : energyValue;
        attribute batteryCharge : energyValue;
        attribute energyPerKmPerKg : Real;

        attribute maxCapacity : massValue;
        attribute hoursPerKm : Real;
        attribute totalDistanceTraveled : lengthValue;
        attribute totalEnergyConsumed : energyValue;
        
    }

    part def LOXRover :> Rover {
        attribute loxCarried : massValue;
    }

    part def RegolithRover :> Rover {
        attribute regolithCarried : massValue;
    }

}
